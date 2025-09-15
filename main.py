from fastapi import ( FastAPI,  Request, Form, UploadFile, File, Body, HTTPException, Query )
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from google.cloud import storage, firestore
import google.oauth2.id_token
from google.auth.transport import requests as google_requests
import urllib.parse
import uvicorn
import re

# Initialize FastAPI app and dependencies
app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Initialize Firebase/Firestore clients
firebase_request_adapter = google_requests.Request()
db = firestore.Client()
storage_client = storage.Client()
BUCKET_NAME = "instagram-clone-457716.appspot.com"

# Utility functions
async def verify_firebase_token(request: Request):
    """Verify Firebase authentication token from cookies."""
    token = request.cookies.get("token")
    if not token:
        return None
    try:
        return google.oauth2.id_token.verify_firebase_token(
            token, 
            firebase_request_adapter
        )
    except ValueError as e:
        print(f"Token verification failed: {str(e)}")
        return None

def get_blob_name_from_url(url: str) -> str:
    """Extract blob name from GCS URL."""
    parsed_url = urllib.parse.urlparse(url)
    blob_name = parsed_url.path.lstrip('/')
    if blob_name.startswith(BUCKET_NAME + '/'):
        blob_name = blob_name[len(BUCKET_NAME) + 1:]
    return urllib.parse.unquote(blob_name)

async def delete_file_from_storage(url: str):
    """Delete file from Google Cloud Storage."""
    if not url:
        return
    try:
        bucket = storage_client.bucket(BUCKET_NAME)
        blob_name = get_blob_name_from_url(url)
        blob = bucket.blob(blob_name)
        if blob.exists():
            blob.delete()
    except Exception as e:
        print(f"Error deleting file from storage: {str(e)}")

async def get_user_data(user_id: str) -> dict:
    """Get user document data from Firestore."""
    user_doc = db.collection("User").document(user_id).get()
    return user_doc.to_dict() if user_doc.exists else {}

async def upload_file_to_storage(
    file: UploadFile, 
    path: str, 
    user_id: str
) -> str:
    """Upload file to Google Cloud Storage and return public URL."""
    bucket = storage_client.bucket(BUCKET_NAME)
    blob = bucket.blob(f"{path}/{user_id}/{file.filename}")
    content = await file.read()
    blob.upload_from_string(content, content_type=file.content_type)
    blob.make_public()
    return blob.public_url

# Authentication routes
@app.get("/login", response_class=HTMLResponse)
async def read_login(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.get("/register", response_class=HTMLResponse)
async def read_register(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})

# API routes
@app.get("/api/current-user-id")
async def get_current_user_id(request: Request):
    user_token = await verify_firebase_token(request)
    if not user_token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return JSONResponse(content={"userId": user_token.get("sub")})

@app.get("/api/search-users")
async def search_users(request: Request, q: str = Query(..., min_length=1)):
    user_token = await verify_firebase_token(request)
    if not user_token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    current_user_id = user_token.get("sub")
    query_lower = q.lower()
    results = []
    
    for doc in db.collection("User").stream():
        user_data = doc.to_dict()
        username = user_data.get("Username", "").lower()
        full_name = user_data.get("fullName", "").lower()
        
        if query_lower in username or query_lower in full_name:
            is_following = db.collection("User").document(current_user_id) \
                .collection("following").document(doc.id).get().exists
                
            results.append({
                "id": doc.id,
                "username": user_data.get("Username"),
                "fullName": user_data.get("fullName"),
                "profilePicURL": user_data.get("profilePicURL"),
                "isFollowing": is_following,
                "showFollowButton": (doc.id != current_user_id)
            })
    
    return JSONResponse(content=results)

@app.post("/api/like-post")
async def like_post(request: Request, data: dict = Body(...)):
    user_token = await verify_firebase_token(request)
    if not user_token or not (post_id := data.get("postId")):
        raise HTTPException(status_code=400, detail="Invalid request")
    
    current_user_id = user_token.get("sub")
    like_ref = db.collection("Post").document(post_id) \
        .collection("likes").document(current_user_id)
    
    if like_ref.get().exists:
        like_ref.delete()
        liked = False
    else:
        like_ref.set({"likedAt": firestore.SERVER_TIMESTAMP})
        liked = True
    
    likes_count = len(list(like_ref.parent.stream()))
    return JSONResponse(content={"liked": liked, "likesCount": likes_count})

@app.get("/api/get-comments/{post_id}")
async def get_comments(post_id: str, limit: int = 5, offset: int = 0):
    comments = []
    query = db.collection("Post").document(post_id) \
        .collection("comments") \
        .order_by("createdAt", direction=firestore.Query.DESCENDING) \
        .offset(offset).limit(limit)
    
    for doc in query.stream():
        comment = doc.to_dict()
        comment["id"] = doc.id
        user_data = await get_user_data(comment.get("userId", ""))
        
        comment.update({
            "username": user_data.get("Username", ""),
            "userProfilePicURL": user_data.get("profilePicURL", ""),
            "createdAt": comment.get("createdAt").isoformat() if comment.get("createdAt") else None
        })
        comments.append(comment)
    
    return JSONResponse(content={"comments": comments})

@app.post("/api/add-comment")
async def add_comment(request: Request, data: dict = Body(...)):
    user_token = await verify_firebase_token(request)
    if not user_token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    post_id = data.get("postId")
    comment_text = data.get("comment", "").strip()
    if not post_id or not comment_text:
        raise HTTPException(status_code=400, detail="Missing postId or comment")
    if len(comment_text) > 200:
        raise HTTPException(status_code=400, detail="Comment exceeds 200 characters")
    
    current_user_id = user_token.get("sub")
    user_data = await get_user_data(current_user_id)
    
    db.collection("Post").document(post_id).collection("comments").add({
        "userId": current_user_id,
        "comment": comment_text,
        "createdAt": firestore.SERVER_TIMESTAMP
    })
    
    return JSONResponse(content={"message": "Comment added successfully"})

@app.post("/api/follow-user")
async def follow_user(request: Request, data: dict = Body(...)):
    user_token = await verify_firebase_token(request)
    if not user_token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    current_user_id = user_token.get("sub")
    user_id_to_follow = data.get("userId")
    if not user_id_to_follow or user_id_to_follow == current_user_id:
        raise HTTPException(status_code=400, detail="Invalid user ID")
    
    timestamp = {"followedAt": firestore.SERVER_TIMESTAMP}
    db.collection("User").document(current_user_id) \
        .collection("following").document(user_id_to_follow).set(timestamp)
    
    db.collection("User").document(user_id_to_follow) \
        .collection("followers").document(current_user_id).set(timestamp)
    
    return JSONResponse(content={"message": "Followed successfully"})

@app.post("/api/unfollow-user")
async def unfollow_user(request: Request, data: dict = Body(...)):
    user_token = await verify_firebase_token(request)
    if not user_token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    current_user_id = user_token.get("sub")
    user_id_to_unfollow = data.get("userId")
    if not user_id_to_unfollow or user_id_to_unfollow == current_user_id:
        raise HTTPException(status_code=400, detail="Invalid user ID")
    
    db.collection("User").document(current_user_id) \
        .collection("following").document(user_id_to_unfollow).delete()
    
    db.collection("User").document(user_id_to_unfollow) \
        .collection("followers").document(current_user_id).delete()
    
    return JSONResponse(content={"message": "Unfollowed successfully"})

@app.delete("/api/delete-post/{post_id}")
async def delete_post(post_id: str, request: Request):
    user_token = await verify_firebase_token(request)
    if not user_token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    current_user_id = user_token.get("sub")
    post_ref = db.collection("Post").document(post_id)
    post_data = post_ref.get().to_dict()
    
    if not post_data or post_data.get("userId") != current_user_id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    await delete_file_from_storage(post_data.get("imageURL"))
    
    for collection in ["likes", "comments"]:
        for doc in post_ref.collection(collection).stream():
            doc.reference.delete()
    
    post_ref.delete()
    return JSONResponse(content={"message": "Post deleted successfully"})

# Page routes
@app.get("/", response_class=HTMLResponse)
async def read_index(request: Request):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    
    user_id = user_token.get("sub")
    user_data = await get_user_data(user_id)
    
    following_ids = [doc.id for doc in 
                    db.collection("User").document(user_id)
                    .collection("following").stream()]
    following_ids.append(user_id)
    
    usernames = []
    for uid in following_ids:
        if user_data := await get_user_data(uid):
            if username := user_data.get("Username"):
                usernames.append(username)
    
    posts = []
    for post_doc in db.collection("Post") \
            .where("Username", "in", usernames) \
            .order_by("Date", direction=firestore.Query.DESCENDING).limit(50).stream():
        
        post_data = post_doc.to_dict()
        post_data["id"] = post_doc.id
        post_data["username"] = post_data.get("Username", "")
        
        if user_data := await get_user_data(post_data.get("userId", "")):
            post_data["userProfilePicURL"] = user_data.get("profilePicURL", "")
        
        post_data["likedByCurrentUser"] = db.collection("Post") \
            .document(post_doc.id) \
            .collection("likes").document(user_id).get().exists
        
        post_data["likesCount"] = len(list(
            db.collection("Post").document(post_doc.id)
            .collection("likes").stream()
        ))
        post_data["commentsCount"] = len(list(
            db.collection("Post").document(post_doc.id)
            .collection("comments").stream()
        ))
        
        posts.append(post_data)
    
    return templates.TemplateResponse(
        "index.html", 
        {"request": request, "user": user_data, "posts": posts}
    )

@app.get("/profile", response_class=HTMLResponse)
async def read_profile(request: Request):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    
    user_id = user_token.get("sub")
    user_data = await get_user_data(user_id)
    username = user_data.get("Username")
    
    if not username:
        return RedirectResponse(url="/edit-profile")
    
    # Get followers and following counts
    followers_count = len(list(
        db.collection("User").document(user_id)
        .collection("followers").stream()
    ))
    following_count = len(list(
        db.collection("User").document(user_id)
        .collection("following").stream()
    ))
    
    # Get user's posts
    posts = []
    for post_doc in db.collection("Post") \
            .where("Username", "==", username) \
            .order_by("Date", direction=firestore.Query.DESCENDING).stream():
        post_data = post_doc.to_dict()
        post_data["id"] = post_doc.id
        posts.append(post_data)
    
    user_data.update({
        "followersCount": followers_count,
        "followingCount": following_count,
        "id": user_id
    })
    
    return templates.TemplateResponse(
        "profile.html",
        {"request": request, "user": user_data, "posts": posts}
    )

@app.get("/user-profile/{user_id}", response_class=HTMLResponse)
async def read_other_profile(request: Request, user_id: str):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    
    current_user_id = user_token.get("sub")
    user_data = await get_user_data(user_id)
    
    if not user_data:
        return RedirectResponse(url="/search")
    
    # Check if current user is following this user
    is_following = db.collection("User").document(current_user_id) \
        .collection("following").document(user_id).get().exists
    
    # Get user's posts and counts
    username = user_data.get("Username")
    posts = []
    if username:
        for post_doc in db.collection("Post") \
                .where("Username", "==", username) \
                .order_by("Date", direction=firestore.Query.DESCENDING).stream():
            posts.append(post_doc.to_dict())
    
    followers_count = len(list(
        db.collection("User").document(user_id)
        .collection("followers").stream()
    ))
    following_count = len(list(
        db.collection("User").document(user_id)
        .collection("following").stream()
    ))
    
    user_data.update({
        "postsCount": len(posts),
        "followersCount": followers_count,
        "followingCount": following_count
    })
    
    return templates.TemplateResponse(
        "other_profile.html",
        {
            "request": request,
            "user": user_data,
            "posts": posts,
            "is_following": is_following,
            "user_id": user_id
        }
    )

@app.get("/user-connections/{user_id}/{connection_type}", response_class=HTMLResponse)
async def read_user_connections(
    request: Request, 
    user_id: str, 
    connection_type: str
):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    
    if connection_type not in ["followers", "following"]:
        return RedirectResponse(url="/profile")
    
    current_user_id = user_token.get("sub")
    user_data = await get_user_data(user_id)
    
    if not user_data:
        return RedirectResponse(url="/search")
    
    # Get connection users
    users = []
    for doc in db.collection("User").document(user_id) \
            .collection(connection_type) \
            .order_by("followedAt", direction=firestore.Query.DESCENDING).stream():
        
        if u_data := await get_user_data(doc.id):
            u_data["id"] = doc.id
            u_data["is_following"] = db.collection("User") \
                .document(current_user_id) \
                .collection("following").document(doc.id).get().exists
            users.append(u_data)
    
    return templates.TemplateResponse(
        "user_connections.html",
        {
            "request": request,
            "users": users,
            "connection_type": connection_type,
            "user": user_data
        }
    )

@app.get("/edit-profile", response_class=HTMLResponse)
async def read_edit_profile(request: Request):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    
    user_id = user_token.get("sub")
    user_data = await get_user_data(user_id)
    
    return templates.TemplateResponse(
        "edit_profile.html",
        {"request": request, "user": user_data}
    )

@app.post("/edit-profile")
async def post_edit_profile(
    request: Request,
    fullName: str = Form(...),
    username: str = Form(...),
    bio: str = Form(""),
    profilePic: UploadFile = File(None),
    removeProfilePic: str = Form("false")
):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    
    user_id = user_token.get("sub")
    user_data = await get_user_data(user_id)
    
    # Validate username
    if not re.match(r'^[a-z0-9_]+$', username):
        return templates.TemplateResponse(
            "edit_profile.html",
            {
                "request": request,
                "user": user_data,
                "error": "Username must contain only lowercase letters, numbers, and underscores.",
                "fullName": fullName,
                "username": username,
                "bio": bio
            }
        )
    
    # Check if username exists (for another user)
    for doc in db.collection("User").where("Username", "==", username).stream():
        if doc.id != user_id:
            return templates.TemplateResponse(
                "edit_profile.html",
                {
                    "request": request,
                    "user": user_data,
                    "error": "Username already exists.",
                    "fullName": fullName,
                    "username": username,
                    "bio": bio
                }
            )
    
    # Prepare update data
    update_data = {
        "fullName": fullName,
        "Username": username,
        "bio": bio
    }
    
    # Handle profile picture
    if profilePic and profilePic.filename:
        await delete_file_from_storage(user_data.get("profilePicURL"))
        update_data["profilePicURL"] = await upload_file_to_storage(
            profilePic, "profile_pics", user_id
        )
    elif removeProfilePic.lower() == "true":
        await delete_file_from_storage(user_data.get("profilePicURL"))
        update_data["profilePicURL"] = firestore.DELETE_FIELD
    elif "profilePicURL" in user_data:
        update_data["profilePicURL"] = user_data["profilePicURL"]
    
    # Update user data
    user_ref = db.collection("User").document(user_id)
    user_ref.update(update_data)
    
    # Update username in posts if changed
    if username != user_data.get("Username"):
        for post_doc in db.collection("Post") \
                .where("userId", "==", user_id).stream():
            post_doc.reference.update({"Username": username})
    
    return RedirectResponse(url="/profile", status_code=303)

@app.get("/post", response_class=HTMLResponse)
async def read_post(request: Request):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    return templates.TemplateResponse("post.html", {"request": request})

@app.post("/post")
async def create_post(
    request: Request,
    image: UploadFile = File(...),
    caption: str = Form(...)
):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    
    user_id = user_token.get("sub")
    user_data = await get_user_data(user_id)
    
    if not user_data or not (username := user_data.get("Username")):
        return RedirectResponse(url="/edit-profile")
    
    # Validate image type
    allowed_types = ["image/jpeg", "image/png", "image/jpg"]
    if image.content_type not in allowed_types:
        # Return a response that will trigger an alert on the frontend
        return JSONResponse(
            status_code=400,
            content={"error": "Invalid image type. Only JPG and PNG images are allowed."}
        )
    
    try:
        # Upload image
        image_url = await upload_file_to_storage(image, "posts", user_id)
        
        # Create post
        db.collection("Post").add({
            "userId": user_id,
            "Username": username,
            "imageURL": image_url,
            "caption": caption,
            "Date": firestore.SERVER_TIMESTAMP
        })
        
        return RedirectResponse(url="/", status_code=303)
    
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Failed to create post: {str(e)}"}
        )

@app.get("/search", response_class=HTMLResponse)
async def read_search(request: Request):
    if not (user_token := await verify_firebase_token(request)):
        return RedirectResponse(url="/login")
    return templates.TemplateResponse("search.html", {"request": request})

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
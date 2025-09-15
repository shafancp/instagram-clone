# 📸 Instagram Clone – FastAPI + Firebase + GCP

A simplified Instagram-like web application built with **FastAPI**, **Firebase Authentication**, **Firestore**, and **Google Cloud Storage**.  
The app enables users to register, log in, upload posts, like, comment, follow/unfollow users, and manage their profiles — all while maintaining secure authentication and efficient storage handling.  

---

## 🚀 Features

### 🔑 Authentication
- **Firebase token validation** (`verify_firebase_token`)  
- Secure login and registration pages  
- Token stored in cookies for session management  

### 👤 User Management
- Register, login, and logout  
- View personal and other users’ profiles  
- Edit profile (username, bio, profile picture)  
- Follow/unfollow users with follower/following counts  
- Search for users by username or full name  

### 🖼️ Post Management
- Create posts with image upload (stored in GCP)  
- View home feed (posts from followed users + self)  
- Like/unlike posts with real-time counts  
- Add comments with timestamps and user info  
- Delete posts (with image, likes, and comments cleanup)  

### 🔍 Social Features
- Search users with follow/unfollow status  
- Paginated comments loading for better performance  
- Followers & following lists with relationship checks  

---

## ⚙️ Key API Endpoints

### Authentication & Helpers
- `verify_firebase_token(request)` → Validates Firebase ID token  
- `get_user_data(user_id)` → Returns authenticated user data  
- `get_current_user_id(request)` → Returns logged-in user ID  

### User & Profile
- `read_register(request)` → Registration page  
- `read_login(request)` → Login page  
- `read_profile(request)` → View own profile  
- `read_other_profile(request, user_id)` → View other user’s profile  
- `read_user_connections(user_id, connection_type)` → Followers/Following list  
- `read_edit_profile(request)` & `post_edit_profile(request, ...)` → Edit profile  

### Posts
- `read_post(request)` → Create post page  
- `create_post(request, image, caption)` → Upload new post  
- `read_index(request)` → Home feed (latest 50 posts from followed users)  
- `delete_post(post_id, request)` → Delete post & cleanup subcollections  

### Social Actions
- `like_post(request, data)` → Like/unlike post  
- `get_comments(post_id, limit, offset)` → Fetch comments with pagination  
- `add_comment(request, data)` → Add new comment  
- `follow_user(request, data)` → Follow another user  
- `unfollow_user(request, data)` → Unfollow user  
- `search_users(request, q)` → Search users  

### Storage Utilities
- `upload_file_to_storage(file, path, user_id)` → Upload images to GCP  
- `delete_file_from_storage(url)` → Delete unused images  
- `get_blob_name_from_url(url)` → Extract GCP blob name  

---

## 📂 Database Design (Firestore)

### **User Collection**
- `userId`: Unique ID  
- `username`: Unique username  
- `fullName`: Display name  
- `bio`: User bio  
- `email`: Registered email  
- `profilePicURL`: Profile picture (GCP URL)  
- `date`: Timestamp of account creation/update  

#### Subcollections
- **Followers** → `followerId`, `followedAt`  
- **Following** → `followedId`, `followedAt`  

---

### **Post Collection**
- `userId`: Author ID  
- `username`: Author username  
- `caption`: Post caption  
- `imageURL`: Post image (GCP URL)  
- `date`: Created timestamp  

#### Subcollections
- **Comments**
  - `comment`: Text content  
  - `username`: Commenter username  
  - `userId`: Commenter ID  
  - `createdAt`: Timestamp  
- **Likes**
  - `userId`: Liker ID  
  - `username`: Liker username  
  - `likedAt`: Timestamp  

---

## 🛠️ Tech Stack
- **Backend**: FastAPI  
- **Auth**: Firebase Authentication  
- **Database**: Firestore (Firebase)  
- **Storage**: Google Cloud Storage (GCP)  
- **Frontend**: Jinja2 templates (server-side rendering)  

---
git clone https://github.com/your-username/instagram-clone-fastapi.git
cd instagram-clone-fastapi

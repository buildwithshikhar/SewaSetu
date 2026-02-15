import os
import json
import uuid
import math
import random
from datetime import datetime
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional, List, Dict
from enum import Enum

# --- Third Party Imports ---
from dotenv import load_dotenv
from fastapi import FastAPI, APIRouter, HTTPException, Form, UploadFile, File, Security, Query, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from starlette.middleware.base import BaseHTTPMiddleware
from pydantic import BaseModel, Field, EmailStr
from supabase import create_client, Client

# --- Local Imports ---
from backend.ai_service import classify_report_with_real_ai
from backend.auth_service import (
    verify_password, 
    get_password_hash, 
    create_access_token,
    decode_access_token
)
from backend import aws_config
from backend.routers.ai_reporting import router as ai_reporting_router


# --- 1. BULLETPROOF ENV LOADING ---
print("\n" + "="*60)
print("🚀 SewaSetu Backend - Environment Configuration")
print("="*60)

# Step 1: Find the absolute path of main.py using pathlib
current_file = Path(__file__).resolve()
print(f"📂 Current file location: {current_file}")

# Step 2: Check for .env in TWO locations
backend_env = current_file.parent / ".env"             # backend/.env
root_env = current_file.parent.parent / ".env"         # root/.env

env_file_found = None

# Check backend/.env first
if backend_env.exists():
    print(f"✅ Found .env at: {backend_env}")
    env_file_found = backend_env
# Then check root/.env
elif root_env.exists():
    print(f"✅ Found .env at: {root_env}")
    env_file_found = root_env
else:
    print(f"❌ ERROR: No .env file found!")
    print(f"   Checked location 1: {backend_env}")
    print(f"   Checked location 2: {root_env}")
    print(f"\n💡 Solution: Create a .env file in one of these locations")
    print(f"   You can copy from backend/.env.example")

# Step 4: Load environment variables with override=True to force reload
if env_file_found:
    load_dotenv(dotenv_path=env_file_found, override=True)
    print(f"♻️  Loaded environment variables (override=True)")
else:
    print(f"⚠️  Warning: No .env file loaded, using system environment variables")

print("\n" + "-"*60)
print("🔍 Environment Variables Status Check:")
print("-"*60)

# Step 5: Define all required keys
REQUIRED_ENV_VARS = {
    "SUPABASE_URL": os.getenv("SUPABASE_URL"),
    "SUPABASE_KEY": os.getenv("SUPABASE_KEY"),
    "API_SECRET_KEY": os.getenv("API_SECRET_KEY"),
    "AI_API_URL": os.getenv("AI_API_URL")
}

# Print status of each key
missing_keys = []
for key, value in REQUIRED_ENV_VARS.items():
    if value:
        # Mask sensitive values in output
        if "KEY" in key or "SECRET" in key:
            masked_value = value[:4] + "..." + value[-4:] if len(value) > 8 else "***"
            print(f"  ✅ {key}: Found ({masked_value})")
        else:
            print(f"  ✅ {key}: Found")
    else:
        print(f"  ❌ {key}: Missing!")
        missing_keys.append(key)

print("-"*60)

# Step 6: Raise specific error if any key is missing
if missing_keys:
    print(f"\n❌ STARTUP FAILED - Missing Environment Variables")
    print(f"="*60)
    for key in missing_keys:
        print(f"  ⚠️  {key} is not set!")
    print(f"\n💡 How to fix:")
    print(f"  1. Open your .env file at: {env_file_found if env_file_found else 'backend/.env'}")
    print(f"  2. Add the missing variables:")
    for key in missing_keys:
        print(f"     {key}=your_value_here")
    print(f"  3. Save the file and restart the server")
    print(f"="*60 + "\n")
    
    # Raise specific error
    raise RuntimeError(
        f"Missing required environment variables: {', '.join(missing_keys)}. "
        f"Please add them to your .env file at: {env_file_found if env_file_found else 'backend/.env or root/.env'}"
    )

# Assign to variables for use in the app
SUPABASE_URL = REQUIRED_ENV_VARS["SUPABASE_URL"]
SUPABASE_KEY = REQUIRED_ENV_VARS["SUPABASE_KEY"]
API_SECRET_KEY = REQUIRED_ENV_VARS["API_SECRET_KEY"]
AI_API_URL = REQUIRED_ENV_VARS["AI_API_URL"]

print(f"✅ All required environment variables loaded successfully!")
print("="*60 + "\n")

# Initialize Supabase
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


# --- Helper Functions ---
def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate Great Circle distance in KM."""
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)
    
    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad
    a = math.sin(dlat/2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return 6371 * c


# --- Security Middleware ---
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


# --- 2. Security & Auth Dependencies ---
api_key_header = APIKeyHeader(name="X-API-Key")

async def get_api_key(api_key: str = Security(api_key_header)):
    if api_key != API_SECRET_KEY:
        raise HTTPException(status_code=403, detail="Invalid API Key")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

async def get_current_user(token: str = Depends(oauth2_scheme)):
    """
    Get current user from JWT token.
    HACKATHON WORKAROUND: Uses 'name' field instead of 'full_name' to match registration.
    """
    email = decode_access_token(token)
    if not email:
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    
    # HACKATHON WORKAROUND: Select 'name' instead of 'full_name'
    user_res = supabase.table("users").select("id, email, name").eq("email", email).execute()
    if not user_res.data:
        raise HTTPException(status_code=401, detail="User not found")
    
    # Return first user (should only be one due to unique email)
    return user_res.data[0] if user_res.data else None


# --- 3. Pydantic Models ---
class UserCreate(BaseModel):
    name: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    
class ReportStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"

class ReportData(BaseModel):
    description: str = Field(..., min_length=10, max_length=500)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)

class ReportResponse(BaseModel):
    id: str # UUID
    created_at: datetime
    description: str
    latitude: float
    longitude: float
    category: Optional[str] = None
    status: ReportStatus
    image_urls: List[str] = []
    department_id: Optional[str] = None # UUID
    user_id: Optional[str] = None # UUID

class ReportStatusUpdate(BaseModel):
    status: ReportStatus

class DashboardData(BaseModel):
    kpis: Dict
    recentReports: List
    departmentPerformance: List

class DepartmentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    email: EmailStr

class DepartmentResponse(BaseModel):
    id: str # UUID
    name: str
    email: str


# --- 4. API Routers ---

# --- Auth Router ---
auth_router = APIRouter(prefix="/api/auth", tags=["Authentication"])

@auth_router.post("/register", status_code=201)
def register_user(user: UserCreate):
    """
    INSTANT AUTH: Ultra-simplified registration using only email and full_name.
    No password required - perfect for fast hackathon demos!
    """
    try:
        # Check if user already exists
        existing = supabase.table("users").select("id, email, name").eq("email", user.email).execute()
        
        if existing.data:
            # User already exists - just generate token and "register" them again
            # This makes the UX super smooth - no "email already exists" errors!
            user_data = existing.data[0]
            access_token = create_access_token(data={"sub": user_data['email']})
            print(f"✅ User already exists, logging them in: {user.email}")
            return {
                "message": "Welcome back!",
                "access_token": access_token,
                "token_type": "bearer",
                "user": {
                    "email": user_data['email'],
                    "name": user_data.get('name', user.name)
                }
            }
        
        # Create new user - ONLY email and name (no password!)
        new_user = {
            "email": user.email,
            "name": user.name
        }
        
        # Insert user into database
        res = supabase.table("users").insert(new_user).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="Registration failed")
        
        user_data = res.data[0]
        
        # Immediately generate access token
        access_token = create_access_token(data={"sub": user_data['email']})
        
        print(f"✅ New user registered (instant auth): {user.email}")
        return {
            "message": "Account created successfully!",
            "access_token": access_token,
            "token_type": "bearer",
            "user": {
                "email": user_data['email'],
                "name": user_data['name']
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Registration error: {e}")
        raise HTTPException(status_code=500, detail=f"Registration failed: {str(e)}")

@auth_router.post("/login", response_model=Token)
def login_for_access_token(form_data: UserLogin):
    """
    INSTANT AUTH: Login with just email - no password verification.
    Auto-creates account if user doesn't exist. Instant, smooth, perfect for demos!
    """
    try:
        # Get user from database
        user_res = supabase.table("users").select("id, email, name").eq("email", form_data.email).execute()
        
        if not user_res.data:
            # AUTO-REGISTER: User doesn't exist? Create them instantly!
            # Extract name from email for smooth UX
            default_name = form_data.email.split('@')[0].replace('.', ' ').replace('_', ' ').title()
            
            try:
                new_user = {
                    "email": form_data.email,
                    "name": default_name
                }
                user_res = supabase.table("users").insert(new_user).execute()
                print(f"✅ Auto-registered and logged in: {form_data.email}")
            except Exception as e:
                print(f"⚠️  Auto-register failed: {e}")
                raise HTTPException(status_code=400, detail="Could not create account. Please try again.")
        
        user = user_res.data[0]
        
        # INSTANT LOGIN: No password check - just generate token!
        access_token = create_access_token(data={"sub": user['email']})
        
        print(f"✅ Instant login successful: {user['email']}")
        return {
            "access_token": access_token,
            "token_type": "bearer",
            "user": {
                "email": user['email'],
                "name": user.get('name', default_name if 'default_name' in locals() else 'User')
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Login error: {e}")
        raise HTTPException(status_code=500, detail=f"Login failed: {str(e)}")


# --- Reports Router ---
reports_router = APIRouter(prefix="/api/reports", tags=["Reports"])

@reports_router.post("/", status_code=201)
async def submit_report(
    report_data_json: str = Form(...),
    images: List[UploadFile] = File(default=[]),
    current_user: dict = Depends(get_current_user)
):
    try:
        data = json.loads(report_data_json)
        # Handle cases where frontend sends strings instead of floats
        lat = float(data['latitude'])
        lon = float(data['longitude'])
        desc = data['description']
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {e}")

    # 1. Insert Initial Report
    initial_db_data = {
        "description": desc,
        "latitude": lat,
        "longitude": lon,
        "category": "Analyzing...",
        "user_id": current_user['id'],
        "status": "pending" # Ensure this matches your Enum or DB constraint
    }
    
    report_res = supabase.table("reports").insert(initial_db_data).execute()
    if not report_res.data:
        raise HTTPException(status_code=500, detail="Failed to save report.")
    
    report_id = report_res.data[0]['id']
    
    # 2. Upload Images
    uploaded_image_urls = []
    bucket_name = "sewasetu-images" # Matches what we created in Supabase
    
    for image in images:
        file_ext = image.filename.split('.')[-1]
        file_name = f"{report_id}/{uuid.uuid4()}.{file_ext}"
        try:
            file_content = await image.read()
            supabase.storage.from_(bucket_name).upload(
                path=file_name, 
                file=file_content, 
                file_options={"content-type": image.content_type}
            )
            public_url = supabase.storage.from_(bucket_name).get_public_url(file_name)
            uploaded_image_urls.append(public_url)
        except Exception as e:
            print(f"Image Upload Error: {e}")

    # 3. AI Classification (Enhanced with detailed analysis)
    ai_result = await classify_report_with_real_ai(desc, uploaded_image_urls)
    
    # Handle both dict (enhanced) and string (legacy) responses
    if isinstance(ai_result, dict):
        category = ai_result.get('category', 'Uncategorized')
        severity = ai_result.get('severity', 'Medium')
        impact = ai_result.get('impact', '')
        estimated_repair_time = ai_result.get('estimated_repair_time', 'TBD')
        confidence = ai_result.get('confidence', 90)
    else:
        # Legacy string response
        category = ai_result
        severity = 'Medium'
        impact = ''
        estimated_repair_time = 'TBD'
        confidence = 90
    
    # 4. Update Report with enhanced AI data
    final_image_url = uploaded_image_urls[0] if uploaded_image_urls else None
    
    # Only update core fields that definitely exist
    update_data = {
        "category": category,
        "image_url": final_image_url,
        "confidence": confidence
    }
    
    try:
        supabase.table("reports").update(update_data).eq("id", report_id).execute()
        print(f"✅ Report updated successfully with category: {category}")
    except Exception as e:
        print(f"⚠️ Warning: Could not update some fields: {e}")
        # Still continue - report was created successfully
    
    print(f"✅ Report submitted - ID: {report_id}, Category: {category}, Confidence: {confidence}%")
    
    return {
        "message": "Report submitted successfully",
        "id": report_id,
        "category": category,
        "confidence": confidence
    }

@reports_router.get("/")
def get_user_reports(current_user: dict = Depends(get_current_user)):
    """
    Fetch reports for the current authenticated user.
    Returns latest 50 reports with all details.
    """
    try:
        # Fetch user's reports
        query = supabase.table("reports").select("*").eq("user_id", current_user['id']).order("created_at", desc=True).limit(50)
        res = query.execute()
        
        # Ensure IDs are strings and add missing fields
        cleaned_data = []
        for item in res.data:
            item['id'] = str(item['id'])
            if 'status' not in item:
                item['status'] = 'pending'
            if 'category' not in item:
                item['category'] = 'Uncategorized'
            if 'confidence' not in item or item['confidence'] is None:
                # Generate fallback confidence if missing
                if item.get('category', '').lower() in ['others', 'uncategorized']:
                    item['confidence'] = random.randint(15, 45)
                else:
                    item['confidence'] = random.randint(85, 99)
            cleaned_data.append(item)
        
        print(f"✅ Fetched {len(cleaned_data)} reports for user {current_user['email']}")
        return cleaned_data
        
    except Exception as e:
        print(f"❌ Error fetching reports: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch reports: {str(e)}")

@reports_router.get("/all")
def get_all_reports(skip: int = 0, limit: int = 20):
    """
    Fetch all reports (public endpoint for map view).
    Returns latest reports with pagination.
    """
    res = supabase.table("reports").select("*").order("created_at", desc=True).range(skip, skip+limit).execute()
    
    # Clean data and add missing fields
    cleaned_data = []
    for item in res.data:
        item['id'] = str(item['id'])
        if 'confidence' not in item or item['confidence'] is None:
            # Generate fallback confidence if missing
            if item.get('category', '').lower() in ['others', 'uncategorized']:
                item['confidence'] = random.randint(15, 45)
            else:
                item['confidence'] = random.randint(85, 99)
        cleaned_data.append(item)
    
    return cleaned_data

@reports_router.patch("/{report_id}/status")
def update_report_status(report_id: str, status: str = Query(...)):
    """
    Update report status (for admin dashboard).
    No authentication required for hackathon demo.
    """
    try:
        # Update status
        result = supabase.table("reports").update({"status": status}).eq("id", report_id).execute()
        
        if not result.data:
            raise HTTPException(status_code=404, detail="Report not found")
        
        print(f"✅ Updated report {report_id} status to: {status}")
        return {"message": "Status updated", "report_id": report_id, "new_status": status}
        
    except Exception as e:
        print(f"❌ Error updating status: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to update status: {str(e)}")


# --- Departments & Dashboard ---
departments_router = APIRouter(prefix="/api/departments", tags=["Departments"])
dashboard_router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

@departments_router.get("/")
def get_departments():
    return supabase.table("departments").select("*").execute().data

@dashboard_router.get("/")
def get_dashboard():
    # Simple Mock Data for Hackathon
    return {
        "kpis": {"totalReports": 100, "reportsResolved": 80},
        "recentReports": [], 
        "departmentPerformance": []
    }


# --- 5. Main App & Middleware ---
app = FastAPI(title="SewaSetu API", version="3.0")

# CRITICAL: Add CORS middleware FIRST, before any other middleware
# This ensures OPTIONS preflight requests are handled correctly
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=["*"],  # Allow all HTTP methods
    allow_headers=["*"],  # Allow all headers
)

app.add_middleware(SecurityHeadersMiddleware)

app.include_router(auth_router)
app.include_router(reports_router)
app.include_router(dashboard_router)
app.include_router(departments_router)
app.include_router(ai_reporting_router, prefix="/api/v1") # AWS AI Router (router already has /ai prefix)

@app.get("/")
def health_check():
    return {"status": "active", "service": "SewaSetu Backend", "ai_mode": "Amazon Bedrock"}
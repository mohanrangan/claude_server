from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.middleware.cors import CORSMiddleware
import anthropic
import os
import json
import socket
import asyncio
import threading
import time
from datetime import datetime, timedelta
import logging
import logging.handlers
import json
from pathlib import Path
from typing import Dict, Tuple, Optional

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Claude API Proxy")

# ============= CONFIGURATION =============
def load_config():
    """Load configuration from config.json file"""
    config_file = Path("config.json")
    
    if not config_file.exists():
        raise RuntimeError("config.json file not found")
    
    # Check file permissions (Unix/Linux)
    try:
        stat_info = config_file.stat()
        if stat_info.st_mode & 0o077:
            logger.warning("Config file has overly permissive permissions")
    except:
        pass  # Skip permission check on Windows
    
    try:
        with open(config_file, 'r') as f:
            return json.load(f)
    except json.JSONDecodeError:
        raise RuntimeError("Invalid JSON in config.json")

# Load configuration
config = load_config()
CLAUDE_API_KEY = config["claude_api_key"]
USERS = config["users"]
DEFAULT_SETTINGS = config["default_settings"]
ALLOWED_ORIGINS = DEFAULT_SETTINGS.get("allowed_origins", ["*"])

if not CLAUDE_API_KEY or CLAUDE_API_KEY == "your_claude_api_key_here":
    raise RuntimeError("Please set your actual Claude API key in config.json")
if not USERS:
    raise RuntimeError("No users configured in config.json")

# ============= GLOBAL INSTANCES =============
# Single Anthropic client (thread-safe, created at startup)
claude_client: Optional[anthropic.Anthropic] = None

# DNS cache for hostname lookups
hostname_cache: Dict[str, Tuple[str, float]] = {}
DNS_CACHE_TTL = 300  # 5 minutes

# Thread-safe rate limiting
rate_limit_lock = asyncio.Lock()
user_request_logs = {}

# ============= QML LOGGING SYSTEM =============
# Create logs directory
logs_dir = Path("logs")
logs_dir.mkdir(exist_ok=True)

# Configure separate loggers for audit and flagged content
audit_logger = logging.getLogger('audit')
flagged_logger = logging.getLogger('flagged')

# Set up file handlers with rotation
audit_handler = logging.handlers.RotatingFileHandler(
    logs_dir / 'audit.log', maxBytes=10*1024*1024, backupCount=5
)
flagged_handler = logging.handlers.RotatingFileHandler(
    logs_dir / 'qml_flagged_alerts.log', maxBytes=10*1024*1024, backupCount=5
)

# Configure formatters
log_formatter = logging.Formatter('%(message)s')
audit_handler.setFormatter(log_formatter)
flagged_handler.setFormatter(log_formatter)

# Add handlers to loggers
audit_logger.addHandler(audit_handler)
audit_logger.setLevel(logging.INFO)
flagged_logger.addHandler(flagged_handler)
flagged_logger.setLevel(logging.WARNING)

def is_qml_response_fast(response_content: str) -> dict:
    """Fast QML detection - check only first 500 characters"""
    # Only check first 500 chars where QML indicators appear
    preview = str(response_content)[:500].lower()
    
    # Quick indicators that appear at start of QML responses
    quick_indicators = [
        '```qml',           # Code block marker (most common)
        'import qtquick',   # Import statement  
        'rectangle {',      # Component start
        'item {',          # Component start
        'component {',      # Component start
        'mousearea {',      # Component start
        'anchors.'         # Property reference
    ]
    
    # Fast single-pass check
    found_indicators = []
    for indicator in quick_indicators:
        if indicator in preview:
            found_indicators.append(indicator)
    
    is_qml = len(found_indicators) > 0
    
    return {
        'is_qml': is_qml,
        'indicators_found': found_indicators,
        'confidence': 'high' if '```qml' in preview else 'medium',
        'checked_chars': len(preview)
    }

def get_message_preview(messages: list, max_sentences: int = 2) -> str:
    """Extract preview from user messages (first few sentences)"""
    full_text = ""
    for msg in messages:
        if msg.get('role') == 'user':
            content = msg.get('content', '')
            full_text += content + " "
    
    # Split into sentences and take first few
    sentences = full_text.split('. ')
    preview = '. '.join(sentences[:max_sentences])
    
    # Truncate if still too long
    if len(preview) > 200:
        preview = preview[:200] + "..."
    
    return preview.strip()

def log_request(username: str, hostname: str, input_preview: str, qml_analysis: dict, 
                tokens: dict, is_flagged: bool = False, full_data: dict = None):
    """Thread-safe logging with dual outputs"""
    
    # Always log to audit file
    audit_entry = {
        'timestamp': datetime.now().isoformat(),
        'username': username,
        'hostname': hostname,
        'input_preview': input_preview,
        'is_qml_response': qml_analysis['is_qml'],
        'qml_confidence': qml_analysis.get('confidence', 'unknown'),
        'tokens': tokens,
        'content_flagged': is_flagged
    }
    audit_logger.info(json.dumps(audit_entry))
    
    # Log to flagged file if non-QML
    if is_flagged and full_data:
        # Truncate response to first 200 characters for efficiency
        truncated_response = str(full_data['response'])[:200]
        if len(str(full_data['response'])) > 200:
            truncated_response += "... [truncated]"
        
        flagged_entry = {
            'timestamp': datetime.now().isoformat(),
            'username': username,
            'hostname': hostname,
            'alert_type': 'NON_QML_RESPONSE',
            'qml_analysis': qml_analysis,
            'input_preview': input_preview,
            'full_request': full_data['request'],
            'response_preview': truncated_response,
            'tokens': tokens
        }
        flagged_logger.warning(json.dumps(flagged_entry))

async def is_rate_limited(api_key: str, user_config: dict) -> bool:
    """Check if user has exceeded their personal rate limit (thread-safe)"""
    async with rate_limit_lock:
        now = datetime.now()
        cutoff = now - timedelta(minutes=1)
        
        if api_key not in user_request_logs:
            user_request_logs[api_key] = []
        
        # Remove old requests
        user_request_logs[api_key] = [t for t in user_request_logs[api_key] if t > cutoff]
        
        # Check against user's personal limit
        user_limit = user_config.get("rate_limit_per_minute", DEFAULT_SETTINGS["rate_limit_per_minute"])
        
        if len(user_request_logs[api_key]) >= user_limit:
            return True
        
        user_request_logs[api_key].append(now)
        return False

async def get_hostname_async(ip: str) -> str:
    """Get hostname with async DNS lookup and caching"""
    current_time = time.time()
    
    # Special case for localhost connections - use actual machine hostname
    if ip in ['127.0.0.1', '::1', 'localhost']:
        try:
            actual_hostname = socket.gethostname().upper()
            logger.info(f"Localhost connection detected (IP: {ip}), using actual machine hostname: {actual_hostname}")
            return actual_hostname
        except Exception as e:
            logger.warning(f"Failed to get local hostname for localhost connection: {e}")
            return "LOCALHOST"
    
    # Check cache first
    if ip in hostname_cache:
        cached_hostname, timestamp = hostname_cache[ip]
        if current_time - timestamp < DNS_CACHE_TTL:
            logger.debug(f"Using cached hostname for {ip}: {cached_hostname}")
            return cached_hostname
    
    # Cache miss or expired - do async DNS lookup
    try:
        loop = asyncio.get_event_loop()
        # Run blocking DNS lookup in thread pool
        hostname_result = await loop.run_in_executor(None, socket.gethostbyaddr, ip)
        hostname = hostname_result[0].upper()
        
        # Cache the result
        hostname_cache[ip] = (hostname, current_time)
        logger.info(f"DNS lookup successful for {ip}: {hostname}")
        return hostname
        
    except Exception as e:
        logger.warning(f"DNS lookup failed for {ip}: {e}")
        # Fallback to IP address
        fallback_hostname = ip.upper()
        logger.info(f"Using IP as hostname fallback: {fallback_hostname}")
        return fallback_hostname

# ============= AUTHENTICATION =============
async def verify_api_key_and_hostname(authorization: str = Header(None), request: Request = None) -> tuple:
    """
    *** THIS FUNCTION VALIDATES THE PROXY API KEY AND HOSTNAME ***
    
    Every request to /claude/messages calls this first (via Depends(verify_api_key_and_hostname))
    If the key is invalid or hostname doesn't match, the request is rejected.
    """
    if not authorization:
        logger.warning("Request missing authorization header")
        raise HTTPException(status_code=401, detail="Missing authorization header")
    
    # Expected format: "Bearer <api_key>"
    parts = authorization.split(" ")
    if len(parts) != 2 or parts[0] != "Bearer":
        logger.warning(f"Invalid authorization format: {authorization[:20]}...")
        raise HTTPException(status_code=401, detail="Invalid authorization format")
    
    api_key = parts[1]
    
    # *** KEY CHECK: Is this key in our users configuration? ***
    if api_key not in USERS:
        logger.warning(f"Invalid API key attempt: {api_key[:10]}...")
        raise HTTPException(status_code=403, detail="Invalid API key")
    
    user_config = USERS[api_key]
    
    # *** HOSTNAME CHECK: Does the client hostname match the configured hostname? ***
    expected_hostname = user_config["hostname"].upper()
    
    # Get actual hostname using async DNS with caching
    actual_hostname = await get_hostname_async(request.client.host)
    
    # Debug logging to help troubleshoot hostname issues
    username = user_config.get("username", "unknown")
    logger.info(f"Hostname check for user {username}: expected='{expected_hostname}', actual='{actual_hostname}', client_ip='{request.client.host}'")
    
    # Validate hostname matches
    if actual_hostname != expected_hostname:
        logger.warning(f"Hostname mismatch for user {username}: expected '{expected_hostname}', got '{actual_hostname}'")
        raise HTTPException(status_code=403, detail=f"Hostname not authorized: expected '{expected_hostname}', got '{actual_hostname}'")
    
    # If we get here, both key and hostname are valid
    username = user_config.get("username", "unknown")
    logger.info(f"Valid authentication for user: {username} from {actual_hostname}")
    return api_key, user_config

# ============= CORS SETUP =============
# If ALLOWED_ORIGINS is "*", allow all origins (internal only!)
if "*" in ALLOWED_ORIGINS or ALLOWED_ORIGINS == ["*"]:
    allow_origins = ["*"]
    logger.warning("CORS: Allowing ALL origins - only use this internally!")
else:
    allow_origins = ALLOWED_ORIGINS

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

# ============= ENDPOINTS =============
@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "ok", "timestamp": datetime.now().isoformat()}

@app.post("/claude/messages")
async def proxy_claude_messages(
    request_data: dict,
    auth_data: tuple = Depends(verify_api_key_and_hostname)
):
    """
    *** THIS IS THE KEY FUNCTION ***
    
    Proxy endpoint for Claude API messages.
    Users send requests here, we forward them to the real Claude API using YOUR key.
    
    Expected request body:
    {
        "model": "claude-3-5-sonnet-20241022",
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": "Hello"}]
    }
    """
    api_key, user_config = auth_data
    username = user_config.get("username", "unknown")
    
    # Per-user rate limiting (async and thread-safe)
    if await is_rate_limited(api_key, user_config):
        user_limit = user_config.get("rate_limit_per_minute", DEFAULT_SETTINGS["rate_limit_per_minute"])
        logger.warning(f"Rate limit exceeded for user {username}: {user_limit} requests/minute")
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    
    # Validate request
    if "messages" not in request_data:
        raise HTTPException(status_code=400, detail="Missing 'messages' field")
    
    if not isinstance(request_data["messages"], list):
        raise HTTPException(status_code=400, detail="'messages' must be a list")
    
    # Safety: enforce per-user max tokens
    max_tokens = request_data.get("max_tokens", 1024)
    user_max_tokens = user_config.get("max_tokens", DEFAULT_SETTINGS["max_tokens"])
    if max_tokens > user_max_tokens:
        logger.warning(f"Token limit exceeded for user {username}: {max_tokens} > {user_max_tokens}")
        max_tokens = user_max_tokens
    
    try:
        # *** HERE: Use shared Anthropic client instance ***
        if claude_client is None:
            logger.error("Claude client not initialized")
            raise HTTPException(status_code=500, detail="Service not available")
        
        # *** HERE: Forward the user's request to the real Claude API ***
        # Build the request, only include system if provided
        create_kwargs = {
            "model": request_data.get("model", "claude-3-7-sonnet-20250219"),
            "max_tokens": max_tokens,
            "messages": request_data["messages"],
            "temperature": request_data.get("temperature", 1.0),
        }
        
        # Only add system if it was provided
        if request_data.get("system"):
            create_kwargs["system"] = request_data["system"]
        
        response = claude_client.messages.create(**create_kwargs)
        
        # *** QML LOGGING: Analyze response and log appropriately ***
        # Fast QML detection on response content
        qml_analysis = is_qml_response_fast(str(response.content))
        
        # Get input preview for logging
        input_preview = get_message_preview(request_data["messages"])
        
        # Determine if content should be flagged
        is_flagged = not qml_analysis['is_qml']
        
        # Prepare token usage info
        token_usage = {
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens
        }
        
        # Log the request (with full data if flagged)
        full_data = None
        if is_flagged:
            full_data = {
                'request': {
                    'messages': request_data["messages"],
                    'system': request_data.get("system"),
                    'max_tokens': max_tokens,
                    'temperature': request_data.get("temperature", 1.0)
                },
                'response': str(response.content)
            }
        
        log_request(
            username=username,
            hostname=user_config["hostname"],
            input_preview=input_preview,
            qml_analysis=qml_analysis,
            tokens=token_usage,
            is_flagged=is_flagged,
            full_data=full_data
        )
        
        # Log success with QML detection info
        qml_status = "QML" if qml_analysis['is_qml'] else "NON-QML"
        logger.info(f"Successful request from user {username} | Tokens used: {response.usage.output_tokens} | Content: {qml_status}")
        
        # *** HERE: Return the response in the same format as Claude API ***
        return {
            "content": response.content,
            "usage": {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
            "model": response.model,
            "stop_reason": response.stop_reason,
        }
    
    except anthropic.APIError as e:
        logger.error(f"Claude API error: {str(e)}")
        raise HTTPException(status_code=502, detail=f"Claude API error: {str(e)}")
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error")

# ============= STARTUP =============
@app.on_event("startup")
async def startup():
    global claude_client
    
    logger.info("Claude API Proxy starting...")
    
    # Initialize single Anthropic client
    try:
        claude_client = anthropic.Anthropic(api_key=CLAUDE_API_KEY)
        logger.info("Claude client initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize Claude client: {e}")
        raise RuntimeError("Could not initialize Claude client")
    
    logger.info(f"Allowed origins: {ALLOWED_ORIGINS}")
    logger.info(f"Configured users: {len(USERS)}")
    logger.info(f"Default rate limit: {DEFAULT_SETTINGS['rate_limit_per_minute']} requests/minute")
    logger.info(f"Default max tokens: {DEFAULT_SETTINGS['max_tokens']}")
    logger.info(f"DNS cache TTL: {DNS_CACHE_TTL} seconds")
    
    # Log user configurations (without showing full API keys)
    for api_key, user_config in USERS.items():
        username = user_config.get("username", "unknown")
        hostname = user_config.get("hostname", "unknown")
        rate_limit = user_config.get("rate_limit_per_minute", DEFAULT_SETTINGS["rate_limit_per_minute"])
        max_tokens = user_config.get("max_tokens", DEFAULT_SETTINGS["max_tokens"])
        logger.info(f"User {username} ({hostname}): {rate_limit} req/min, {max_tokens} max tokens")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

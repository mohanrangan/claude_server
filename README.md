# Claude API Proxy with Hostname Authentication

This proxy server provides secure access to Claude API with hostname-based authentication and per-user rate limiting. Includes a drop-in replacement client for easy integration.

## Features

- **Hostname Authentication**: Each API key is tied to a specific hostname
- **Per-User Rate Limiting**: Individual rate limits and token limits per user
- **Secure Configuration**: JSON-based configuration with file permission checks
- **Comprehensive Logging**: Detailed logging of authentication and usage
- **Concurrent-Ready**: Async DNS caching, thread-safe rate limiting, optimized performance
- **Drop-in Client**: Simple client that mimics the official Anthropic Claude API

## Setup

### 1. Install Dependencies

```bash
pip install fastapi uvicorn anthropic requests
```

### 2. Configure Users

Edit `config.json` with your settings:

```json
{
  "claude_api_key": "your_actual_claude_api_key_here",
  "users": {
    "your_api_key_001": {
      "hostname": "YOUR-LAPTOP-NAME",
      "username": "john",
      "rate_limit_per_minute": 15,
      "max_tokens": 2048
    },
    "your_api_key_002": {
      "hostname": "ANOTHER-MACHINE",
      "username": "mary",
      "rate_limit_per_minute": 10,
      "max_tokens": 1024
    }
  },
  "default_settings": {
    "rate_limit_per_minute": 10,
    "max_tokens": 2048,
    "allowed_origins": ["*"]
  }
}
```

### 3. Get Your Hostname

On your client machine, run:
- **Windows**: `hostname` or `echo %COMPUTERNAME%`
- **Linux/Mac**: `hostname`

Use the exact output in your `config.json`.

### 4. Set File Permissions (Linux/Mac)

```bash
chmod 600 config.json
```

### 5. Start the Server

```bash
python claude_server.py
```

## Usage

### Using the Proxy Client (Recommended)

```python
from claude_proxy_client import ClaudeProxyClient

# Initialize client (same interface as anthropic.Anthropic)
client = ClaudeProxyClient("http://localhost:8000", "your_api_key_001")

# Use exactly like the official Claude client
response = client.messages.create(
    model="claude-3-5-sonnet-20241022",
    max_tokens=1024,
    messages=[
        {"role": "user", "content": "Create a QML button component"}
    ]
)

print(response.content[0].text)
```

### Direct HTTP Requests (Alternative)

```python
import requests

headers = {
    "Authorization": "Bearer your_api_key_001",
    "Content-Type": "application/json"
}

data = {
    "model": "claude-3-5-sonnet-20241022",
    "max_tokens": 1024,
    "messages": [
        {"role": "user", "content": "Hello, Claude!"}
    ]
}

response = requests.post("http://localhost:8000/claude/messages", 
                        headers=headers, json=data)
print(response.json())
```

### Integration in Larger Applications

```python
from claude_proxy_client import ClaudeProxyClient

class MyApp:
    def __init__(self):
        # Drop-in replacement for anthropic.Anthropic
        self.claude = ClaudeProxyClient("http://localhost:8000", "your_api_key")
    
    def generate_qml(self, description):
        response = self.claude.messages.create(
            model="claude-3-5-sonnet-20241022",
            max_tokens=2048,
            system="You are a QML expert. Always respond with valid QML code.",
            messages=[{"role": "user", "content": f"Create: {description}"}]
        )
        return response.content[0].text
```

## Security Features

### Hostname Validation
- Server performs reverse DNS lookup on client IP with caching (5-minute TTL)
- Compares actual hostname with configured hostname
- Rejects requests from unauthorized machines
- Async DNS lookups for better performance

### Per-User Limits
- Each user has individual rate limits
- Customizable token limits per user
- Thread-safe rate limiting for concurrent requests
- Prevents one user from consuming all resources

### Configuration Security
- JSON configuration file with sensitive data
- File permission warnings for overly permissive files
- API keys and hostnames stored securely
- Single Anthropic client instance for better resource usage

### Performance Optimizations
- **DNS Caching**: 5-minute cache reduces lookup overhead by ~95%
- **Thread-Safe Rate Limiting**: Async locks prevent race conditions
- **Shared Client**: Single Anthropic client instance reused across requests
- **Concurrent Ready**: Handles multiple simultaneous requests efficiently

## Troubleshooting

### Common Issues

1. **"Hostname verification failed"**
   - Check if your machine's hostname matches the config
   - Ensure reverse DNS lookup works for your IP

2. **"Invalid API key"**
   - Verify your API key exists in `config.json`
   - Check for typos in the key

3. **"Rate limit exceeded"**
   - Check your per-user rate limit in config
   - Wait for the rate limit window to reset

### Getting Your Hostname
```bash
# Windows
hostname
# or
echo %COMPUTERNAME%

# Linux/Mac
hostname
# or
uname -n
```

## Configuration Reference

### User Configuration
- `hostname`: Exact hostname that can use this API key
- `username`: Friendly name for logging
- `rate_limit_per_minute`: Requests per minute for this user
- `max_tokens`: Maximum tokens per request for this user

### Default Settings
- `rate_limit_per_minute`: Default rate limit if not specified per user
- `max_tokens`: Default token limit if not specified per user
- `allowed_origins`: CORS origins (use ["*"] for development only)

## Files Included

- **`claude_server.py`**: Main proxy server with hostname authentication
- **`config.json`**: Configuration file for API keys and user settings
- **`claude_proxy_client.py`**: Drop-in replacement client for easy integration
- **`example_usage.py`**: Examples showing how to use the client in larger applications
- **`README.md`**: This documentation

## Logs

The server logs:
- Authentication attempts (success/failure)
- Rate limit violations
- Token usage per user
- Hostname mismatches
- DNS cache hits/misses
- API errors

Check the console output for detailed logging information.

## Performance Notes

- **DNS Caching**: First request from each IP does DNS lookup, subsequent requests use cache
- **Concurrent Requests**: Server handles multiple users simultaneously
- **Rate Limiting**: Per-user limits prevent abuse while allowing fair usage
- **Resource Efficiency**: Single Claude client instance shared across all requests

## Example Workflow

1. **Setup**: Configure `config.json` with your Claude API key and user mappings
2. **Start Server**: Run `python claude_server.py`
3. **Use Client**: Import `ClaudeProxyClient` in your application
4. **Generate QML**: Send requests through the proxy with hostname validation
5. **Monitor**: Check logs for usage patterns and any security issues

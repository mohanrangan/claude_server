"""
Simple Claude Proxy Client

A drop-in replacement for the official Anthropic Claude client that routes
requests through your secure proxy server instead of directly to Claude.

Usage:
    # Instead of: client = anthropic.Anthropic(api_key="claude_key")
    client = ClaudeProxyClient("http://localhost:8000", "your_proxy_key")
    
    # Server controls model selection:
    response = client.messages.create(
        max_tokens=1024,
        messages=[{"role": "user", "content": "Hello"}]
    )
"""

import requests
import json
import getpass
import os
from typing import List, Dict, Any, Optional
from dataclasses import dataclass


@dataclass
class Usage:
    """Token usage information"""
    input_tokens: int
    output_tokens: int


@dataclass
class ContentBlock:
    """Content block in Claude response"""
    type: str
    text: str


@dataclass
class Message:
    """Claude message response"""
    content: List[ContentBlock]
    usage: Usage
    model: str
    stop_reason: str


class Messages:
    """Messages API endpoint handler"""
    
    def __init__(self, proxy_url: str, api_key: str, username: str = None):
        self.proxy_url = proxy_url.rstrip('/')
        self.api_key = api_key
        
        # Auto-detect username if not provided
        if username is None:
            username = getpass.getuser()
        
        self.username = username
        self.session = requests.Session()
        self.session.headers.update({
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'X-Username': username
        })
    
    def create(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 1024,
        temperature: float = 0.1,
        system: Optional[str] = None,
        **kwargs
    ) -> Message:
        """
        Create a message using Claude via the proxy server.
        Server controls model selection.
        
        Args:
            messages: List of message dicts with 'role' and 'content'
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature
            system: System prompt (optional)
            **kwargs: Additional parameters
            
        Returns:
            Message object with response content and metadata
            
        Raises:
            requests.HTTPError: If the request fails
            ValueError: If the response format is invalid
        """
        # Build request payload (server controls model selection)
        payload = {
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            **kwargs
        }
        
        # Add system prompt if provided
        if system:
            payload["system"] = system
        
        try:
            # Send request to proxy server
            response = self.session.post(
                f"{self.proxy_url}/claude/messages",
                json=payload,
                timeout=60  # 60 second timeout
            )
            
            # Handle HTTP errors
            if response.status_code == 401:
                raise requests.HTTPError("Authentication failed - check your API key")
            elif response.status_code == 403:
                raise requests.HTTPError("Access denied - username not authorized or invalid key")
            elif response.status_code == 429:
                raise requests.HTTPError("Rate limit exceeded - please wait before retrying")
            elif response.status_code >= 400:
                error_detail = response.json().get('detail', 'Unknown error') if response.headers.get('content-type', '').startswith('application/json') else response.text
                raise requests.HTTPError(f"Request failed ({response.status_code}): {error_detail}")
            
            # Parse response
            data = response.json()
            
            # Convert to Claude API format
            content_blocks = []
            for item in data["content"]:
                content_blocks.append(ContentBlock(
                    type=item.get("type", "text"),
                    text=item.get("text", "")
                ))
            
            usage = Usage(
                input_tokens=data["usage"]["input_tokens"],
                output_tokens=data["usage"]["output_tokens"]
            )
            
            return Message(
                content=content_blocks,
                usage=usage,
                model=data["model"],
                stop_reason=data["stop_reason"]
            )
            
        except requests.exceptions.Timeout:
            raise requests.HTTPError("Request timed out - server may be overloaded")
        except requests.exceptions.ConnectionError:
            raise requests.HTTPError(f"Could not connect to proxy server at {self.proxy_url}")
        except json.JSONDecodeError:
            raise ValueError("Invalid response format from proxy server")
        except KeyError as e:
            raise ValueError(f"Missing field in response: {e}")


class ClaudeProxyClient:
    """
    Claude Proxy Client - Drop-in replacement for anthropic.Anthropic
    
    Routes requests through your secure proxy server instead of directly to Claude.
    Provides the same interface as the official Claude client.
    """
    
    def __init__(self, proxy_url: str, api_key: str, username: str = None):
        """
        Initialize the proxy client.
        
        Args:
            proxy_url: URL of your proxy server (e.g., "http://localhost:8000")
            api_key: Your proxy API key (not the Claude API key)
            username: Username for validation. If None, auto-detects from system
        """
        self.proxy_url = proxy_url
        self.api_key = api_key
        self.messages = Messages(proxy_url, api_key, username)
    
    def health_check(self) -> Dict[str, Any]:
        """
        Check if the proxy server is healthy.
        
        Returns:
            Dict with status and timestamp
            
        Raises:
            requests.HTTPError: If health check fails
        """
        try:
            response = requests.get(f"{self.proxy_url.rstrip('/')}/health", timeout=10)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            raise requests.HTTPError(f"Health check failed: {e}")


# Convenience function for quick usage
def create_client(proxy_url: str, api_key: str) -> ClaudeProxyClient:
    """
    Create a Claude proxy client instance.
    
    Args:
        proxy_url: URL of your proxy server
        api_key: Your proxy API key
        
    Returns:
        ClaudeProxyClient instance
    """
    return ClaudeProxyClient(proxy_url, api_key)


if __name__ == "__main__":
    # Example usage
    print("Claude Proxy Client Example")
    print("=" * 30)
    
    # Initialize client (username auto-detected from system)
    client = ClaudeProxyClient(
        proxy_url="http://localhost:8000",
        api_key="your_api_key_here"  # Replace with your actual proxy API key
    )
    
    # Health check
    try:
        health = client.health_check()
        print(f"✅ Server is healthy: {health}")
        print(f"🔑 Using username: {client.messages.username}")
    except Exception as e:
        print(f"❌ Health check failed: {e}")
        exit(1)
    
    # Example message
    try:
        response = client.messages.create(
            max_tokens=100,
            messages=[
                {"role": "user", "content": "Create a simple QML Rectangle component with red background"}
            ]
        )
        
        print(f"\n📝 Response from {response.model}:")
        print(f"🔤 Tokens: {response.usage.input_tokens} in, {response.usage.output_tokens} out")
        print(f"📄 Content:\n{response.content[0].text}")
        
    except Exception as e:
        print(f"❌ Request failed: {e}")

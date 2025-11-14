"""
Example usage of Claude Proxy Client in a larger application

This demonstrates how to integrate the proxy client into your existing codebase
as a drop-in replacement for the official Anthropic client.
"""

from claude_proxy_client import ClaudeProxyClient
import json


class QMLGenerator:
    """Example class showing integration in a larger application"""
    
    def __init__(self, proxy_url: str, api_key: str):
        # Initialize the proxy client (same interface as anthropic.Anthropic)
        self.claude = ClaudeProxyClient(proxy_url, api_key)
        
        # QML-specific system prompt for better results
        self.qml_system_prompt = """You are a QML expert. Always respond with valid QML code.
        Focus on creating clean, functional QML components. Use proper QML syntax and structure.
        Include necessary imports like 'import QtQuick 2.15' when needed."""
    
    def generate_component(self, description: str, max_tokens: int = 2048) -> str:
        """
        Generate a QML component based on description.
        
        Args:
            description: What kind of QML component to create
            max_tokens: Maximum tokens for the response
            
        Returns:
            Generated QML code as string
        """
        try:
            response = self.claude.messages.create(
                max_tokens=max_tokens,
                system=self.qml_system_prompt,
                messages=[
                    {"role": "user", "content": f"Create a QML component: {description}"}
                ]
            )
            
            # Extract the QML code from the response
            qml_code = response.content[0].text
            
            print(f"✅ Generated QML ({response.usage.output_tokens} tokens)")
            return qml_code
            
        except Exception as e:
            print(f"❌ Failed to generate QML: {e}")
            return ""
    
    def improve_component(self, existing_qml: str, improvement_request: str) -> str:
        """
        Improve an existing QML component.
        
        Args:
            existing_qml: Current QML code
            improvement_request: What improvements to make
            
        Returns:
            Improved QML code
        """
        try:
            response = self.claude.messages.create(
                max_tokens=3000,
                system=self.qml_system_prompt,
                messages=[
                    {"role": "user", "content": f"Here's my current QML code:\n\n{existing_qml}"},
                    {"role": "user", "content": f"Please improve it: {improvement_request}"}
                ]
            )
            
            improved_code = response.content[0].text
            print(f"✅ Improved QML ({response.usage.output_tokens} tokens)")
            return improved_code
            
        except Exception as e:
            print(f"❌ Failed to improve QML: {e}")
            return existing_qml  # Return original on failure


class QMLWorkflow:
    """Example workflow class for QML development"""
    
    def __init__(self, proxy_url: str, api_key: str):
        self.generator = QMLGenerator(proxy_url, api_key)
        self.components = {}  # Store generated components
    
    def create_ui_workflow(self, ui_description: str) -> dict:
        """
        Complete workflow to create a UI with multiple components.
        
        Args:
            ui_description: Description of the UI to create
            
        Returns:
            Dictionary with component names and their QML code
        """
        print(f"🚀 Starting UI creation workflow: {ui_description}")
        
        # Step 1: Generate main layout
        print("\n📋 Step 1: Creating main layout...")
        main_layout = self.generator.generate_component(
            f"Main layout for: {ui_description}. Include proper structure and placeholders for components."
        )
        self.components["MainLayout"] = main_layout
        
        # Step 2: Generate individual components (example)
        print("\n🔧 Step 2: Creating individual components...")
        
        # Button component
        button_qml = self.generator.generate_component(
            "A reusable button component with hover effects and click handling"
        )
        self.components["CustomButton"] = button_qml
        
        # Input field component
        input_qml = self.generator.generate_component(
            "A text input field with validation and styling"
        )
        self.components["CustomInput"] = input_qml
        
        print(f"\n✅ Workflow complete! Generated {len(self.components)} components")
        return self.components
    
    def save_components(self, output_dir: str = "generated_qml"):
        """Save all generated components to files"""
        import os
        
        os.makedirs(output_dir, exist_ok=True)
        
        for name, code in self.components.items():
            filename = f"{output_dir}/{name}.qml"
            with open(filename, 'w') as f:
                f.write(code)
            print(f"💾 Saved {filename}")


def main():
    """Example main function showing different usage patterns"""
    
    # Configuration - replace with your actual values
    PROXY_URL = "http://localhost:8000"
    API_KEY = "qml-forge-mohan"  # Replace with your actual proxy API key
    
    print("Claude Proxy Client - Example Usage")
    print("=" * 40)
    
    # Test 1: Basic client usage
    print("\n🧪 Test 1: Basic client functionality")
    try:
        client = ClaudeProxyClient(PROXY_URL, API_KEY)
        
        # Health check
        health = client.health_check()
        print(f"✅ Server health: {health['status']}")
        
        # Simple request
        response = client.messages.create(
            max_tokens=500,
            messages=[
                {"role": "user", "content": "Create a simple QML Rectangle with blue background and white text saying 'Hello World'"}
            ]
        )
        
        print(f"📝 Generated QML:")
        print(response.content[0].text)
        
    except Exception as e:
        print(f"❌ Basic test failed: {e}")
        return
    
    # Test 2: Using the QML Generator class
    print("\n🧪 Test 2: QML Generator class")
    try:
        generator = QMLGenerator(PROXY_URL, API_KEY)
        
        qml_code = generator.generate_component(
            "A modern button with rounded corners, gradient background, and smooth animations"
        )
        
        if qml_code:
            print("✅ QML Generator working!")
            print(f"Generated code preview:\n{qml_code[:200]}...")
        
    except Exception as e:
        print(f"❌ QML Generator test failed: {e}")
    
    # Test 3: Complete workflow
    print("\n🧪 Test 3: Complete UI workflow")
    try:
        workflow = QMLWorkflow(PROXY_URL, API_KEY)
        
        components = workflow.create_ui_workflow(
            "A simple login form with username, password fields and a login button"
        )
        
        # Save components to files
        workflow.save_components("example_output")
        
        print(f"✅ Workflow complete! Generated components: {list(components.keys())}")
        
    except Exception as e:
        print(f"❌ Workflow test failed: {e}")
    
    print("\n🎉 Example usage complete!")


if __name__ == "__main__":
    main()

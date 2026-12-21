from ollama import ollama, create_tool_function
import argparse
import os


# Define built-in tools available in this harness
def shell_command(args):
    """Execute a shell command. Use single-quoted strings for safety."""
    return {"result": f"Shell: {args}"}


def generate_image(prompt):
    """Generate an image using the image generation tool."""
    return {"result": f"Image generated: {prompt}"}


# Create tool definitions for use with LLM
BUILTIN_TOOLS = [
    create_tool_function(
        name="shell",
        description="Execute shell commands to interact with your filesystem and environment. Use this for running ls, cat, grep, etc.",
        parameters_schema={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "The shell command to execute (use single quotes for arguments containing spaces)"}
            },
            "required": ["command"]
        }
    ),
    create_tool_function(
        name="generate_image", 
        description="Generate an image from a text prompt using AI. Supports various styles and subjects.",
        parameters_schema={
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Text description of the image to generate"}
            },
            "required": ["prompt"]
        }
    ),
]

def convert_to_ascii(input_string) -> str:
    """Convert string to bytes, remove non-ASCII bytes (emojis, special chars), decode back."""
    ascii_bytes = input_string.encode('utf-8')
    ascii_bytes = bytes(b for b in ascii_bytes if b < 128)
    return ascii_bytes.decode('utf-8', errors='ignore')

def copy_if_available(dest,src,key):
    try:
        if key in src:
            dest[key] = src[key]
    except:
        if hasattr(src,key):
            dest[key] = getattr(src,key)
def main():
    """Entry point for the tiny harness CLI."""
    parser = argparse.ArgumentParser(
        description="Tiny Ollama Harness - Run Ollama completions from CLI"
    )
    
    # Config file argument (optional)
    parser.add_argument(
        "-c", "--config",
        help="Path to config file with URL, model, presets, and other settings"
    )
    
    parser.add_argument(
        "-r", "--role",
        default=None,
        help="Role name to load from config file (if config contains 'roles' section). Use -c/--config with this to select a role."
    )
    
    # Direct arguments (use if no config file or to override)
    parser.add_argument(
        "-u", "--url",
        default="http://localhost:11434",
        help="Ollama server URL (default: http://localhost:11434)"
    )
    
    parser.add_argument(
        "-m", "--model",
        default=None,
        help="Model name to use (reads from config if not provided)"
    )
    
    parser.add_argument(
        "-a", "--action",
        choices=["complete", "chat", "embed", "list_models", "pull", "delete"],
        default="complete",
        help="Action to perform (default: complete)"
    )
    
    parser.add_argument(
        "-p", "--prompt",
        help="Prompt text for completion/chat actions"
    )
    
    parser.add_argument(
        "--messages",
        help="JSON array of messages for chat action (alternative to -p)"
    )
    
    parser.add_argument(
        "-t", "--text",
        help="Text to embed for embed action"
    )
    
    parser.add_argument(
        "-s", "--system",
        default=None,
        help="System prompt override"
    )
    
    parser.add_argument(
        "-l", "--limit",
        type=int,
        default=5,
        help="Number of models to list (for list_models)"
    )
    
    args = parser.parse_args()
    
    active_config = {}
    
    # Load config file if provided FIRST (before creating client)
    if args.config:
        try:
            import json
            with open(args.config) as f:
                config = json.load(f)

            #copy default values to active config
            if "default" in config and isinstance(config["default"], dict):
                defaults = config["default"]
                copy_if_available(active_config,defaults,"url")
                copy_if_available(active_config,defaults,"timeout")
                copy_if_available(active_config,defaults,"model")
            
            # Check if config has roles section (nested structure)
            if "roles" in config and isinstance(config["roles"], dict):
                # Load from selected role or use first/default role
                role_name = args.role
                available_roles = list(config["roles"].keys())
                
                if role_name:
                    if role_name not in config["roles"]:
                        print(f"Warning: Role '{role_name}' not found. Available roles: {', '.join(available_roles)}")
                        if args.verbose:
                            print(f"[Config] Hint: Use one of the available role names, or omit --role to auto-select first.")
                        return 1

                    # Load from the selected role
                    role_config = config["roles"][role_name]
                    
                    copy_if_available(active_config,role_config,"url")
                    copy_if_available(active_config,role_config,"model")
                    copy_if_available(active_config,role_config,"system")
                    copy_if_available(active_config,role_config,"allowed_tools")  # list of allowed tools (empty=[] for none, None/* for all)

        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"Warning: Could not load config file {args.config}: {e}")
    copy_if_available(active_config,args,"url")
    copy_if_available(active_config,args,"model")
    copy_if_available(active_config,args,"timeout")

    client = ollama(url=active_config["url"], model=active_config["model"])
    
    # Execute action
    action = args.action
    
    if action == "complete":
        prompt = args.prompt
        if not prompt:
            print("Error: No prompt provided for 'complete' action")
            return 1
        
        # Prepare request
        kwargs = {"prompt": prompt, "system": args.system}
        response = client.complete(**kwargs)
        print(convert_to_ascii(response))
    
    elif action == "chat":
        messages = []
        if args.messages:
            import json
            try:
                messages = json.loads(args.messages)
            except json.JSONDecodeError:
                print("Error: Invalid JSON for --messages")
                return 1
        
        # Determine which tools to use based on allowed_tools config or default
        active_config.get("allowed_tools")
        
        # Default: no tools unless explicitly enabled via allowed_tools
        if "allowed_tools" in active_config:
            allowed_tools = active_config["allowed_tools"]
            
            if allowed_tools is None or allowed_tools == "*":
                # Allow all builtin tools
                tool_list = BUILTIN_TOOLS
            elif allowed_tools == []:
                # No tools allowed
                tool_list = []
            else:
                # Specific tools allowed (by name)
                tool_list = [t for t in BUILTIN_TOOLS if t["name"] in allowed_tools]
        else:
            tool_list = []  # Default: no tools
        
        # Prepare request with optional temperature and system prompt
        kwargs = {"messages": messages}
        if args.system:
            kwargs["system"] = args.system
        
        if tool_list:
            kwargs["tools"] = tool_list
        
        response = client.chat(**kwargs)
        
        # Print response, handling tool calls if present
        if "tool_calls" in response and response["tool_calls"]:
            print(f"\n[TOOL CALLS]")
            for tool_call in response["tool_calls"]:
                func_name = tool_call.get("function", {}).get("name", "")
                args_str = tool_call.get("function", {}).get("arguments", {})
                print(f"Calling {func_name} with: {args_str}")
            
            # Execute tool calls and show results
            for tool_call in response["tool_calls"]:
                func_name = tool_call.get("function", {}).get("name", "")
                args_dict = tool_call.get("function", {}).get("arguments", {})
                
                if func_name in ["shell", "generate_image"]:
                    # Find the matching function
                    for builtin_tool in BUILTIN_TOOLS:
                        if builtin_tool["name"] == func_name:
                            try:
                                result = eval(builtin_tool["name"])(**args_dict)  # Safe way to call function
                                print(f"Result from {func_name}: {result}")
                                break
                            except Exception as e:
                                print(f"Error calling {func_name}: {e}")
                else:
                    if func_name not in ["shell", "generate_image"]:
                        print(f"[UNKNOWN TOOL]: {func_name} - skipping (not implemented)")
        else:
            # Response is a dict with message content, handle it properly
            if isinstance(response, dict) and "message" in response:
                message_content = response["message"].get("content", "")
                print(convert_to_ascii(message_content))
            else:
                # Fallback for other response types
                import json as j
                print(j.dumps({"response": str(response)}))
    
    elif action == "embed":
        text = args.text
        if not text:
            print("Error: No text provided for 'embed' action")
            return 1
        
        embedding = client.embed(text=text)
        print(embedding)
    
    elif action == "list_models":
        models = client.list_models()
        import json as j
        print(j.dumps({"models": models}))
    
    elif action == "pull":
        model_name = args.model or input("Model name to pull: ")
        success = client.pull(model_name=model_name)
        if success:
            print(f"Successfully pulled {model_name}")
            return 0
        else:
            return 1
    
    elif action == "delete":
        model_name = args.model or input("Model name to delete: ")
        success = client.delete(model_name=model_name)
        if success:
            print(f"Successfully deleted {model_name}")
            return 0
        else:
            return 1
    
    return 0


if __name__ == "__main__":
    exit(main())

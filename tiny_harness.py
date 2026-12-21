from ollama import ollama
import argparse
import os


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
        
        # Prepare request with optional temperature and system prompt
        kwargs = {"messages": messages}
        if args.system:
            kwargs["system"] = args.system
        
        response = client.chat(**kwargs)
        print(convert_to_ascii(response))
    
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

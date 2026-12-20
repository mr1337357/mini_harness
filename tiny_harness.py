from ollama import ollama
import argparse


def convert_to_ascii(input_string) -> str:
    """Convert string to bytes, remove non-ASCII bytes (emojis, special chars), decode back."""
    ascii_bytes = input_string.encode('utf-8')
    ascii_bytes = bytes(b for b in ascii_bytes if b < 128)
    return ascii_bytes.decode('utf-8', errors='ignore')


def main():
    """Entry point for the tiny harness CLI."""
    parser = argparse.ArgumentParser(
        description="Tiny Ollama Harness - Run Ollama completions from CLI"
    )
    
    # Config file argument (optional)
    parser.add_argument(
        "-c", "--config",
        help="Path to config file with URL, model, and other settings"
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
    
    # Load config file if provided FIRST (before creating client)
    if args.config:
        try:
            import json
            with open(args.config) as f:
                config = json.load(f)
            
            if config.get("url"):
                args.url = config["url"]
            if config.get("model") and not args.model:
                args.model = config["model"]
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"Warning: Could not load config file {args.config}: {e}")
    
    # Create Ollama client AFTER parsing config
    client = ollama(url=args.url, model=args.model)
    
    # Execute action
    action = args.action
    
    if action == "complete":
        prompt = args.prompt
        if not prompt:
            print("Error: No prompt provided for 'complete' action")
            return 1
        
        response = client.complete(prompt=prompt, system=args.system)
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
        
        response = client.chat(messages=messages, system=args.system)
        print(response)
    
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

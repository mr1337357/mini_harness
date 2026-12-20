#!/usr/bin/env python3
"""
AI Runner - Standalone CLI Interface for Ollama Harness

Allows users to interact with Ollama via command line, passing URL, model, and prompt
via arguments. Also supports model management operations and tool-use (function calling).

Usage:
    ai_runner.py chat --model llama2 --prompt "What is Python?"
    ai_runner.py complete --model mistral --prompt "Explain quantum physics."
    ai_runner.py complete-tools --model llama3 --prompt "Search for *.py files"  # Uses tools!
    ai_runner.py list-models
    ai_runner.py pull --model codellama
    ai_runner.py delete --model old-model
    ai_runner.py embed --text "hello world"
"""

import argparse
import sys
import os

# Try to import our local ollama module
try:
    from ollama import (
        ollama_complete,
        ollama_chat,
        ollama_embed,
        ollama_list_models,
        ollama_pull,
        ollama_delete,
        ollama_complete_with_tools,
        ollama_complete_with_tools_multiturn,
        OLLAMA_URL as DEFAULT_OLLAMA_URL,
        DEFAULT_MODEL as DEFAULT_MODEL_NAME,
    )
except ImportError:
    # Fall back to import if ollama.py is in a different location
    try:
        from ollama_harness.ollama import (
            ollama_complete,
            ollama_chat,
            ollama_embed,
            ollama_list_models,
            ollama_pull,
            ollama_delete,
            OLLAMA_URL as DEFAULT_OLLAMA_URL,
            DEFAULT_MODEL as DEFAULT_MODEL_NAME,
        )
    except (ImportError, ModuleNotFoundError):
        # Import requests and recreate basic functions if module not found
        import requests

        DEFAULT_OLLAMA_URL = "http://localhost:11434"


def get_default_ollama_url():
    """Get the default Ollama server URL."""
    env_url = os.environ.get("OLLAMA_HOST")
    if env_url:
        return f"http://{env_url}"
    return DEFAULT_OLLAMA_URL


def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        prog="ai_runner.py",
        description="AI Runner - Ollama CLI interface for inline bash scripts",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python ai_runner.py chat --model llama2 --prompt "What is Python?"
  python ai_runner.py complete --model mistral --prompt "Explain AI."
  python ai_runner.py list-models
  python ai_runner.py pull --model codellama
  python ai_runner.py delete --model old-model
  python ai_runner.py embed --text "hello world"
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Chat command
    chat_parser = subparsers.add_parser(
        "chat", help="Chat with a model (multi-turn or single message)"
    )
    chat_parser.add_argument(
        "--model", "-m", default=None, help="Model name to use (default: from env or ollama.py)"
    )
    chat_parser.add_argument(
        "--prompt", "-p", required=True, help="User prompt for the chat"
    )
    chat_parser.add_argument(
        "--system",
        "-s",
        default=None,
        help="System prompt to set before messages",
    )
    chat_parser.add_argument(
        "--context", "-c", dest="context", type=int, default=None, help="Context length"
    )
    chat_parser.set_defaults(func=run_chat)

    # Complete command (for single completion/generation)
    complete_parser = subparsers.add_parser(
        "complete",
        help="Get text completion or generation from a model",
    )
    complete_parser.add_argument(
        "--model", "-m", default=None, help="Model name to use"
    )
    complete_parser.add_argument(
        "--prompt", "-p", required=True, help="Prompt text to complete"
    )
    complete_parser.add_argument(
        "--system",
        "-s",
        default=None,
        help="System prompt for generation",
    )
    complete_parser.set_defaults(func=run_complete)

    # List models command
    list_models_parser = subparsers.add_parser(
        "list-models",
        help="List all available models on the Ollama server",
    )
    list_models_parser.add_argument(
        "--all", "-a", action="store_true", help="Show detailed model info"
    )
    list_models_parser.set_defaults(func=run_list_models)

    # Pull command
    pull_parser = subparsers.add_parser(
        "pull", help="Pull a model from the Ollama registry"
    )
    pull_parser.add_argument(
        "--model", "-m", required=True, help="Name of the model to pull"
    )
    pull_parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        default=False,  # Override default verbose from ollama.py if needed
        help="Show detailed progress (Ollama handles this)",
    )
    pull_parser.set_defaults(func=run_pull)

    # Delete command
    delete_parser = subparsers.add_parser(
        "delete", help="Delete a local model"
    )
    delete_parser.add_argument(
        "--model", "-m", required=True, help="Name of the model to delete"
    )
    delete_parser.add_argument(
        "--force", "-f", action="store_true", help="Force deletion even if in use"
    )
    delete_parser.set_defaults(func=run_delete)

    # Embed command
    embed_parser = subparsers.add_parser(
        "embed", help="Generate text embeddings"
    )
    embed_parser.add_argument(
        "--model", "-m", default=None, help="Model to use for embeddings"
    )
    embed_parser.add_argument(
        "--text", "-t", required=True, help="Text to embed"
    )
    embed_parser.set_defaults(func=run_embed)

    # Complete with tools command (new - enables function calling)
    complete_tools_parser = subparsers.add_parser(
        "complete-tools",
        help="Get completion with tool-use capability (function calling enabled)"
    )
    complete_tools_parser.add_argument(
        "--model", "-m", required=True, help="Model that supports tools (e.g., llama3, mistral)"
    )
    complete_tools_parser.add_argument(
        "--prompt", "-p", required=True, help="Prompt text to complete"
    )
    complete_tools_parser.add_argument(
        "--system", "-s", default=None, help="System prompt"
    )
    complete_tools_parser.add_argument(
        "--max-turns", type=int, default=5, help="Max tool call cycles"
    )
    complete_tools_parser.set_defaults(func=run_complete_with_tools)

    # Health check command
    health_parser = subparsers.add_parser("health", help="Check Ollama server health")
    health_parser.set_defaults(func=run_health)

    args = parser.parse_args()

    # If no command specified, default to chat
    if not args.command:
        args.command = "chat"
        args.func = run_chat
        args.prompt = ""
    
    return args


def run_health(args):
    """Check Ollama server health."""
    url = get_default_ollama_url()
    
    try:
        result = ollama_list_models()  # This uses GET request to /api/tags
        
        if result is None:
            print(f"✗ Cannot connect to Ollama at http://{url}")
            print("   Make sure Ollama is running locally or the URL is correct.")
        elif not result:
            print("No models found. Is Ollama running?")
        else:
            print(f"✓ Ollama server is healthy")
            print(f"Available models: {', '.join(result[:3])}..." if len(result) > 3 else f"✓ Ollama server is healthy (models: {', '.join(result)})")
            
    except Exception as e:
        print(f"✗ Error checking health: {e}")


def run_chat(args):
    """Run chat with a model."""
    url = get_default_ollama_url()
    ollama_url = f"http://{url}" if not url.startswith("http") else url
    
    try:
        result = ollama_chat(
            messages=args.prompt,
            model=args.model or DEFAULT_MODEL_NAME,
            system=args.system,
        )
        
        print(f"Model: {args.model or DEFAULT_MODEL_NAME}")
        print(f"Response:\n{result}")
        
        if args.command == "chat":
            # For chat with messages list
            if isinstance(args.prompt, str):
                result = ollama_chat(
                    messages=[{"role": "user", "content": args.prompt}],
                    model=args.model or DEFAULT_MODEL_NAME,
                    system=args.system,
                )
                print(f"Model: {args.model or DEFAULT_MODEL_NAME}")
                print(f"Response:\n{result}")
        else:
            # Default behavior for chat subcommand - use complete actually
            result = ollama_complete(
                prompt=args.prompt,
                model=args.model or DEFAULT_MODEL_NAME,
                system=args.system,
            )
            print(f"Model: {args.model or DEFAULT_MODEL_NAME}")
            print(f"Response:\n{result}")
            
    except Exception as e:
        print(f"✗ Error during chat: {e}")


def run_complete(args):
    """Run text completion (no tools)."""
    url = get_default_ollama_url()
    ollama_url = f"http://{url}" if not url.startswith("http") else url
    
    try:
        result = ollama_complete(
            prompt=args.prompt,
            model=args.model or DEFAULT_MODEL_NAME,
            system=args.system,
        )
        
        print(f"Model: {args.model or DEFAULT_MODEL_NAME}")
        print(f"Response:\n{result}")
            
    except Exception as e:
        print(f"✗ Error during completion: {e}", file=sys.stderr)


def run_complete_with_tools(args):
    """Run completion with tool-use capability."""
    from ollama import ollama_complete_with_tools_multiturn
    
    try:
        response_text, tool_results = ollama_complete_with_tools_multiturn(
            prompt=args.prompt,
            model=args.model,
            system=args.system,
            max_turns=args.max_turns,
        )
        
        print(f"Model: {args.model}")
        print(f"Max turns: {args.max_turns}")
        
        if tool_results:
            print(f"\nTool calls made: {len(tool_results)}")
            for i, tr in enumerate(tool_results, 1):
                print(f"  {i}. {tr['tool']}: {tr['arguments']}")
                result_preview = str(tr['result'])[:200] + "..." if len(str(tr['result'])) > 200 else tr['result']
                print(f"     Result: {result_preview}")
        
        print(f"\nFinal Response:\n{response_text}")
            
    except Exception as e:
        print(f"✗ Error during tool-enabled completion: {e}", file=sys.stderr)


def run_list_models(args):
    """List available models."""
    try:
        models = ollama_list_models()
        
        if not models:
            print("No models found. Is Ollama running?")
            return
        
        print("Available models:")
        for i, model in enumerate(models, 1):
            print(f"  {i}. {model}")
            
        if args.all:
            # Show more details if requested
            try:
                import requests
                url = get_default_ollama_url()
                response = requests.get(f"http://{url}/api/tags", timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    for model_info in data.get("models", []):
                        print(f"\n  --- {model_info['name']} ---")
                        print(f"    Digest: {model_info.get('digest', 'N/A')}")
            except Exception as e:
                print(f"  (Could not get detailed info: {e})")
            
    except Exception as e:
        print(f"✗ Error listing models: {e}", file=sys.stderr)


def run_pull(args):
    """Pull a model from the registry."""
    try:
        print(f"Pulling model: {args.model}")
        
        def progress_callback(completed, total):
            """Callback for pull progress."""
            percentage = (completed / total * 100) if total > 0 else 100
            print(f"  Progress: {percentage:.1f}% ({completed}/{total} layers)")
            
        success = ollama_pull(args.model, progress_callback=progress_callback)
        
        if success:
            print(f"\n✓ Model '{args.model}' pulled successfully!")
        else:
            print(f"\n✗ Failed to pull model '{args.model}'")
            
    except KeyboardInterrupt:
        print("\n  Pull cancelled by user.")
        sys.exit(0)
    except Exception as e:
        print(f"✗ Error pulling model: {e}", file=sys.stderr)


def run_delete(args):
    """Delete a local model."""
    try:
        print(f"Deleting model: {args.model}")
        
        if args.force:
            print("  --force flag set, will delete even if model is in use")
        
        success = ollama_delete(args.model, force=args.force)
        
        if success:
            print(f"\n✓ Model '{args.model}' deleted successfully!")
        else:
            print(f"\n✗ Failed to delete model '{args.model}'")
            
    except KeyboardInterrupt:
        print("\n  Delete cancelled by user.")
        sys.exit(0)
    except Exception as e:
        print(f"✗ Error deleting model: {e}", file=sys.stderr)


def run_embed(args):
    """Generate embeddings for text."""
    try:
        result = ollama_embed(
            text=args.text,
            model=args.model or DEFAULT_MODEL_NAME,
        )
        
        if isinstance(result, list):
            print(f"Embedding vector ({len(result)} dimensions):")
            print(f"  [{', '.join(str(x) for x in result[:5])}...]")
            print(f"\nDimension: {len(result)}")
            
            # Print full embedding to file/stdout if requested via env var
            embed_file = os.environ.get("EMBED_FILE")
            if embed_file:
                with open(embed_file, "w") as f:
                    json_result = {"embedding": result, "model": args.model or DEFAULT_MODEL_NAME}
                    import json
                    json.dump(json_result, f)
                print(f"\nEmbedding saved to: {embed_file}")
        else:
            print(result)
            
    except Exception as e:
        print(f"✗ Error generating embeddings: {e}", file=sys.stderr)


def main():
    """Main entry point."""
    args = parse_arguments()
    
    # Override default OLLAMA_URL if set via environment
    import os
    env_url = os.environ.get("OLLAMA_HOST")
    if env_url and not hasattr(args, 'model') or (hasattr(args, 'model') and args.model):
        # Only use env var if no URL specified in the call
        pass
    
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nOperation cancelled.")
        sys.exit(0)


if __name__ == "__main__":
    main()

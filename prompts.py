from langfuse import get_client


def get_prompt_text(name: str, default: str) -> str:
    lf = get_client()
    try:
        return lf.get_prompt(name, label="production", type="text", cache_ttl_seconds=60).prompt
    except Exception:
        try:
            lf.create_prompt(name=name, prompt=default, labels=["production"], type="text")
        except Exception:
            pass
        return default

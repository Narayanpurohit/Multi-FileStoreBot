#@cantarellabots

import aiohttp
from config import LOGGER
#@cantarellabots
log = LOGGER(__name__)
#@cantarellabots

async def shorten_url(url: str, api_key: str, domain: str) -> str:
    """Shorten a URL using an AdLinkFly-compatible API.

    Returns the original URL on provider errors so the verification flow
    remains usable even when the shortener service is temporarily unavailable.
    """
    if not api_key or not domain:
        return url

    domain = domain.strip()
    if not domain.startswith(("http://", "https://")):
        domain = f"https://{domain}"
    api_url = f"{domain.rstrip('/')}/api"
    params = {"api": api_key, "url": url}

    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(api_url, params=params) as resp:
                body = await resp.text()
                if resp.status == 401 or resp.status == 403:
                    log.error(
                        "Shortener authentication rejected (HTTP %s). Check the API key and provider API access for domain %s.",
                        resp.status, domain
                    )
                    return url
                if resp.status != 200:
                    log.warning("Shortener API returned HTTP %s for domain %s", resp.status, domain)
                    return url

                # Providers may return JSON or a plain shortened URL.
                shortened = ""
                try:
                    import json
                    data = json.loads(body)
                except (ValueError, TypeError):
                    data = None

                if isinstance(data, dict):
                    if str(data.get("status", "")).lower() == "success":
                        shortened = (data.get("shortenedUrl") or data.get("shortened_url") or data.get("short_url") or "").strip()
                    elif data.get("shortenedUrl") or data.get("shortened_url") or data.get("short_url"):
                        shortened = (data.get("shortenedUrl") or data.get("shortened_url") or data.get("short_url") or "").strip()
                    else:
                        log.warning("Shortener returned HTTP 200 but no success URL (JSON keys: %s)", ",".join(data.keys())[:180])
                elif isinstance(body, str) and body.strip().startswith(("http://", "https://")):
                    shortened = body.strip()
                else:
                    log.warning("Shortener returned HTTP 200 with an unrecognized response format")

                if shortened.startswith(("http://", "https://")):
                    log.info("URL shortened successfully via %s", domain)
                    return shortened
                return url

    except aiohttp.ClientError as exc:
        log.error("Shortener API network error for %s: %s", domain, type(exc).__name__)
        return url
    except Exception as exc:
        log.error("Shortener API error for %s: %s", domain, type(exc).__name__)
        return url

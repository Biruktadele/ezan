"""
Headless Browser Research Module (Playwright).

Provides autonomous web search and webpage extraction capabilities for JARVIS
using headless Chromium (`/usr/bin/chromium` or Playwright's managed Chromium).
"""

import html
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import requests

from config import DATA_DIR
from core.security import is_blocked_browser_host

SNAPSHOTS_DIR = DATA_DIR / "snapshots"
DEFAULT_TIMEOUT_MS = 15000
DEFAULT_MAX_CHARS = 3500
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def find_browser_executable() -> Optional[str]:
    """Locate a compatible local Chromium/Chrome binary, or None to use Playwright's default."""
    candidates = [
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        shutil.which("chromium") or "",
        shutil.which("google-chrome") or "",
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    return None


def validate_http_url(url: str) -> Optional[str]:
    """Ensure URL has an http or https scheme and a valid network host."""
    raw = (url or "").strip()
    if not raw:
        return None
    lower = raw.lower()
    if lower.startswith(("javascript:", "data:", "file:", "vbscript:", "about:", "mailto:")):
        return None
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    try:
        _ = parsed.port
    except ValueError:
        return None
    if not parsed.hostname:
        return None
    if is_blocked_browser_host(raw):
        return None
    return raw


def _clean_text(text: str, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in (text or "").splitlines()]
    compact = "\n".join(ln for ln in lines if ln)
    if len(compact) > max_chars:
        compact = compact[:max_chars] + "\n... [truncated]"
    return compact


def _unwrap_ddg_url(href: str) -> str:
    """Decode DuckDuckGo `/l/?uddg=...` redirect links into direct target URLs."""
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    return href


class JarvisBrowser:
    """Stateless-per-call headless Chromium wrapper with strict timeouts and cleanup."""

    def __init__(
        self,
        executable_path: Optional[str] = None,
        snapshots_dir: Path = SNAPSHOTS_DIR,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ):
        self.executable_path = executable_path if executable_path is not None else find_browser_executable()
        self.snapshots_dir = Path(snapshots_dir)
        self.timeout_ms = timeout_ms

    def _launch_browser(self, playwright):
        launch_kwargs: Dict[str, Any] = {
            "headless": True,
            "args": [
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
            ],
        }
        if self.executable_path:
            launch_kwargs["executable_path"] = self.executable_path
        return playwright.chromium.launch(**launch_kwargs)

    def browse_url(
        self,
        url: str,
        extract: str = "text",
        screenshot: bool = False,
        max_chars: int = DEFAULT_MAX_CHARS,
    ) -> str:
        """
        Open a URL in headless Chromium and return readable text or extracted links.
        Optionally captures a screenshot to `data/snapshots/`.
        """
        safe_url = validate_http_url(url)
        if not safe_url:
            return f"[ERROR] Invalid or unsupported URL: {url!r} (only http/https supported)."

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return "[ERROR] Playwright is not installed in the JARVIS virtual environment."

        extract_mode = (extract or "text").strip().lower()

        try:
            with sync_playwright() as p:
                browser = self._launch_browser(p)
                try:
                    context = browser.new_context(
                        user_agent=USER_AGENT,
                        viewport={"width": 1280, "height": 800},
                    )
                    page = context.new_page()
                    page.set_default_timeout(self.timeout_ms)
                    page.goto(safe_url, wait_until="domcontentloaded", timeout=self.timeout_ms)
                    try:
                        page.wait_for_load_state("networkidle", timeout=3000)
                    except Exception:
                        pass

                    title = (page.title() or "").strip() or "(Untitled)"
                    final_url = page.url

                    shot_note = ""
                    if screenshot:
                        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
                        shot_path = self.snapshots_dir / f"web_{int(time.time())}.png"
                        page.screenshot(path=str(shot_path), full_page=False)
                        shot_note = f"\nScreenshot saved: {shot_path}"

                    if extract_mode == "links":
                        links = page.evaluate(
                            """() => {
                                const seen = new Set();
                                const out = [];
                                for (const a of document.querySelectorAll('a[href]')) {
                                    const href = a.href || '';
                                    const text = (a.innerText || '').trim().replace(/\\s+/g, ' ');
                                    if (!href.startsWith('http') || !text || seen.has(href)) continue;
                                    seen.add(href);
                                    out.push({text: text.slice(0, 90), href});
                                    if (out.length >= 25) break;
                                }
                                return out;
                            }"""
                        )
                        formatted = "\n".join(f"- {item['text']}: {item['href']}" for item in links)
                        body = formatted or "(No visible HTTP links found)"
                    else:
                        raw_text = page.evaluate(
                            """() => {
                                const clone = document.body ? document.body.cloneNode(true) : null;
                                if (!clone) return '';
                                for (const sel of ['script', 'style', 'noscript', 'svg', 'nav', 'footer']) {
                                    clone.querySelectorAll(sel).forEach(el => el.remove());
                                }
                                return clone.innerText || '';
                            }"""
                        )
                        body = _clean_text(raw_text, max_chars=max_chars) or "(Page returned no readable text)"

                    return (
                        f"Title: {title}\n"
                        f"URL: {final_url}{shot_note}\n\n"
                        f"{body}"
                    )
                finally:
                    browser.close()
        except Exception as exc:
            return f"[ERROR] Failed to browse '{safe_url}': {exc}"

    @staticmethod
    def _strip_html(raw: str) -> str:
        return html.unescape(re.sub(r"<[^>]+>", "", raw or "")).strip()

    @staticmethod
    def _simplify_query(query: str) -> str:
        """Drop verbose words for retry searches when a query returns no hits."""
        noise = {
            "documentation", "docs", "official", "tutorial", "guide",
            "latest", "how", "to", "what", "is", "the", "for", "of", "on", "in",
        }
        words = [w for w in re.split(r"\s+", (query or "").strip()) if w.lower() not in noise]
        return " ".join(words).strip()

    @staticmethod
    def _source_priority(url: str) -> int:
        """Lower score = higher priority official technical source."""
        host = (urlparse(url).hostname or "").lower()
        preferred = (
            "wiki.archlinux.org",
            "archlinux.org",
            "wiki.hypr.land",
            "wiki.hyprland.org",
            "hypr.land",
            "hyprland.org",
            "docs.python.org",
            "react.dev",
            "threejs.org",
            "developer.mozilla.org",
            "electronjs.org",
            "github.com",
        )
        for idx, domain in enumerate(preferred):
            if host == domain or host.endswith("." + domain):
                return idx
        if host.startswith("docs.") or host.startswith("wiki.") or host.endswith(".readthedocs.io"):
            return 50
        return 100

    def _ddg_http_search(self, query: str, limit: int) -> List[Dict[str, str]]:
        """Fast HTTP search against DuckDuckGo HTML without browser launch overhead."""
        r = requests.get(
            f"https://html.duckduckgo.com/html/?q={quote_plus(query)}",
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            timeout=10,
        )
        if r.status_code != 200 or not r.text:
            return []
        text = r.text
        link_matches = re.findall(
            r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            text,
            flags=re.S,
        )
        snippet_matches = re.findall(
            r'class="result__snippet"[^>]*>(.*?)</(?:a|div|span)>',
            text,
            flags=re.S,
        )
        results: List[Dict[str, str]] = []
        seen_urls = set()
        for idx, (href, raw_title) in enumerate(link_matches):
            clean_href = _unwrap_ddg_url(html.unescape(href))
            if not clean_href.startswith("http") or clean_href in seen_urls:
                continue
            seen_urls.add(clean_href)
            title = self._strip_html(raw_title) or "Untitled"
            snippet = self._strip_html(snippet_matches[idx]) if idx < len(snippet_matches) else ""
            results.append({"title": title, "url": clean_href, "snippet": snippet, "source": "web"})
            if len(results) >= limit * 2:
                break
        return results

    def _arch_wiki_search(self, query: str, limit: int) -> List[Dict[str, str]]:
        """Official Arch Linux Wiki MediaWiki API search with progressive term narrowing."""
        stop = {"arch", "linux", "archlinux", "documentation", "docs", "official", "guide", "tutorial"}
        words = [w for w in re.split(r"\s+", (query or "").strip()) if w.lower() not in stop]
        candidates = []
        if words:
            candidates.append(" ".join(words))
            if len(words) > 1:
                candidates.append(words[0])
        elif query.strip():
            candidates.append(query.strip())

        out: List[Dict[str, str]] = []
        seen = set()
        for q_try in candidates:
            r = requests.get(
                "https://wiki.archlinux.org/api.php",
                params={"action": "query", "list": "search", "srsearch": q_try, "srlimit": limit * 2, "format": "json"},
                headers={"User-Agent": "JARVIS-Assistant/2.0 (Arch Linux)"},
                timeout=8,
            )
            if r.status_code != 200:
                continue
            items = r.json().get("query", {}).get("search", [])
            for it in items:
                title = it.get("title", "")
                if not title or title in seen:
                    continue
                # Skip translated mirror titles unless explicitly requested
                if re.search(r"\([^)]+\)$", title):
                    continue
                seen.add(title)
                url = f"https://wiki.archlinux.org/title/{quote_plus(title.replace(' ', '_'))}"
                snippet = self._strip_html(it.get("snippet", ""))
                out.append({"title": f"{title} - ArchWiki", "url": url, "snippet": snippet, "source": "archwiki"})
                if len(out) >= limit:
                    return out
            if out:
                return out
        return out

    def _hyprland_wiki_search(self, query: str) -> List[Dict[str, str]]:
        """Direct lookup against the official Hyprland Wiki."""
        ql = (query or "").lower()
        pages = [("Hyprland Wiki", "https://wiki.hypr.land/")]
        if "ipc" in ql or "socket" in ql or "hyprctl" in ql:
            pages.insert(0, ("IPC - Hyprland Wiki", "https://wiki.hypr.land/IPC/"))
        elif "config" in ql or "bind" in ql or "window" in ql:
            pages.insert(0, ("Configuring - Hyprland Wiki", "https://wiki.hypr.land/Configuring/"))

        out: List[Dict[str, str]] = []
        for title, url in pages[:2]:
            try:
                r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=8)
                if r.status_code == 200 and r.text:
                    desc_m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']', r.text, re.I)
                    snippet = html.unescape(desc_m.group(1)).strip() if desc_m else "Official Hyprland documentation page."
                    out.append({"title": title, "url": url, "snippet": snippet, "source": "hyprland"})
            except Exception:
                pass
        return out

    def _stackexchange_search(self, query: str, limit: int) -> List[Dict[str, str]]:
        """Official public StackExchange JSON API fallback."""
        ql = (query or "").lower()
        site = "unix" if any(t in ql for t in ("arch", "linux", "pacman", "systemd", "wayland", "hyprland", "bash")) else "stackoverflow"
        r = requests.get(
            "https://api.stackexchange.com/2.3/search/advanced",
            params={"order": "desc", "sort": "relevance", "q": query, "site": site, "pagesize": min(limit, 4)},
            headers={"User-Agent": "JARVIS-Assistant/2.0 (Arch Linux)"},
            timeout=8,
        )
        if r.status_code != 200:
            return []
        items = r.json().get("items", [])
        return [
            {
                "title": html.unescape(it.get("title", "StackExchange")),
                "url": it.get("link", ""),
                "snippet": f"Accepted answer: {'yes' if it.get('is_answered') else 'no'} · Score: {it.get('score', 0)}",
                "source": site,
            }
            for it in items
            if it.get("link")
        ]

    def _github_repo_search(self, query: str, limit: int) -> List[Dict[str, str]]:
        """Official GitHub REST repository search fallback."""
        r = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": query, "per_page": min(limit, 5)},
            headers={"User-Agent": "JARVIS-Assistant/2.0 (Arch Linux)", "Accept": "application/vnd.github+json"},
            timeout=8,
        )
        if r.status_code != 200:
            return []
        items = r.json().get("items", [])
        return [
            {
                "title": it.get("full_name", "GitHub Repository"),
                "url": it.get("html_url", ""),
                "snippet": (it.get("description") or "").strip(),
                "source": "github",
            }
            for it in items
            if it.get("html_url")
        ]

    def _wikipedia_search(self, query: str, limit: int) -> List[Dict[str, str]]:
        """Wikipedia MediaWiki API fallback for general reference."""
        r = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": limit, "format": "json"},
            headers={"User-Agent": "JARVIS-Assistant/2.0 (Arch Linux)"},
            timeout=8,
        )
        if r.status_code != 200:
            return []
        items = r.json().get("query", {}).get("search", [])
        out: List[Dict[str, str]] = []
        for it in items:
            title = it.get("title", "")
            if not title:
                continue
            url = f"https://en.wikipedia.org/wiki/{quote_plus(title.replace(' ', '_'))}"
            snippet = self._strip_html(it.get("snippet", ""))
            out.append({"title": f"{title} - Wikipedia", "url": url, "snippet": snippet, "source": "wikipedia"})
        return out

    def web_search(self, query: str, max_results: int = 5) -> str:
        """
        Perform multi-provider web research with automatic query simplification,
        official-source ranking (Arch Wiki, Hyprland Wiki, GitHub, official docs),
        and clean fallback APIs.
        """
        q = (query or "").strip()
        if not q:
            return "Search query cannot be empty."

        limit = max(1, min(int(max_results or 5), 10))
        simplified = self._simplify_query(q)
        queries_to_try = [q] + ([simplified] if simplified and simplified.lower() != q.lower() else [])
        collected: List[Dict[str, str]] = []
        seen_urls = set()

        def add_results(items: List[Dict[str, str]]):
            for it in items:
                u = (it.get("url") or "").strip()
                if not u or u in seen_urls:
                    continue
                seen_urls.add(u)
                collected.append(it)

        # 1. Opportunistic DuckDuckGo HTML search (single attempt; never retry rate-limited responses)
        try:
            add_results(self._ddg_http_search(q, limit))
        except Exception:
            pass

        # 2. Official Hyprland Wiki & Arch Wiki APIs for Linux/Arch/Hyprland topics
        q_lower = q.lower()
        if "hyprland" in q_lower or "hyprctl" in q_lower:
            try:
                add_results(self._hyprland_wiki_search(q))
            except Exception:
                pass

        linux_terms = ("arch", "pacman", "hyprland", "wayland", "systemd", "nvidia", "pipewire", "linux", "kitty")
        if not collected or any(t in q_lower for t in linux_terms):
            try:
                add_results(self._arch_wiki_search(simplified or q, min(3, limit)))
            except Exception:
                pass

        # 3. Official StackExchange API for technical/troubleshooting queries
        if len(collected) < limit:
            try:
                add_results(self._stackexchange_search(simplified or q, min(3, limit)))
            except Exception:
                pass

        # 4. GitHub API fallback for repo/library queries or sparse results
        if len(collected) < limit or any(t in q_lower for t in ("github", "repo", "library", "release", "package")):
            try:
                add_results(self._github_repo_search(simplified or q, min(3, limit)))
            except Exception:
                pass

        # 5. Wikipedia API fallback if still empty
        if not collected:
            try:
                add_results(self._wikipedia_search(simplified or q, min(3, limit)))
            except Exception:
                pass

        if not collected:
            return (
                f"No reliable web results were found for '{q}' even after trying "
                "alternative terms, Arch Wiki, GitHub, and Wikipedia."
            )

        # Prioritize official documentation & primary repositories
        collected.sort(key=lambda it: self._source_priority(it.get("url", "")))
        top = collected[:limit]

        lines = [f"Verified web research results for '{q}':"]
        for idx, item in enumerate(top, start=1):
            title = item.get("title", "Untitled")
            url = item.get("url", "")
            snippet = item.get("snippet", "")
            lines.append(f"{idx}. [{title}]({url})")
            if snippet:
                lines.append(f"   Summary: {snippet}")
        return "\n".join(lines)

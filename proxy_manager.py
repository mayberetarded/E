# proxy_manager.py
import os
import random
import threading
import time
import json
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import requests

TEST_URLS = [
    "https://api.ipify.org?format=json",
    "https://httpbin.org/ip",
]

DEFAULT_TIMEOUT = 8  # seconds

class ProxyManager:
    """
    Manages a pool of proxies in multiple formats and schemes.
    - Supported formats per line:
        1) ip:port
        2) ip:port:user:pass
        3) scheme://ip:port
        4) scheme://user:pass@ip:port
       where scheme in {http, https, socks4, socks5}
    - Validates proxies with a lightweight GET request.
    - Keeps a list of live proxies; prunes dead ones automatically.
    - Can return a random live proxy in requests-compatible dict form.
    - Also exposes low-level parser for one proxy string.
    """

    def __init__(self):
        self.proxies: List[str] = []            # raw proxy strings as loaded
        self.valid_proxies: List[str] = []      # subset of self.proxies that passed validation
        self.lock = threading.Lock()
        self.last_check: Optional[str] = None
        self.config_file = "proxy_config.json"
        
        # Load existing configuration if available
        self.load_config()

    def load_config(self):
        """Load proxy configuration from file"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                    self.proxies = config.get('proxies', [])
                    self.valid_proxies = config.get('valid_proxies', [])
                    self.last_check = config.get('last_check', None)
                    print(f"Loaded {len(self.proxies)} proxies, {len(self.valid_proxies)} valid from config")
        except Exception as e:
            print(f"Error loading proxy config: {e}")

    def save_config(self):
        """Save proxy configuration to file"""
        try:
            config = {
                'proxies': self.proxies,
                'valid_proxies': self.valid_proxies,
                'last_check': self.last_check,
                'last_save': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2)
        except Exception as e:
            print(f"Error saving proxy config: {e}")

    # -------------------------- Loading & Parsing --------------------------

    def load_proxies(self, proxy_text: str) -> int:
        """
        Load proxies from a multi-line string. Returns the total loaded count.
        """
        items = []
        for line in (proxy_text or "").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            items.append(line)

        with self.lock:
            self.proxies = items
            # reset valid list; will be repopulated by validate_all_proxies
            self.valid_proxies = []
            self.save_config()
        return len(items)

    def _normalize(self, p: str) -> Optional[str]:
        """
        Normalize to a url-like string with explicit scheme/auth when possible.
        Returns a string like scheme://user:pass@host:port or scheme://host:port
        If no scheme provided, assume http.
        """
        s = p.strip()
        if "://" in s:
            # Already has scheme
            return s

        parts = s.split(":")
        if len(parts) == 2:
            host, port = parts
            scheme = "http"
            return f"{scheme}://{host}:{port}"
        elif len(parts) == 4:
            host, port, user, pwd = parts
            scheme = "http"
            return f"{scheme}://{user}:{pwd}@{host}:{port}"
        else:
            return None

    def _parse_proxy(self, proxy_str: str) -> Optional[Dict[str, str]]:
        """
        Convert a raw proxy string into a requests-compatible dict.
        Supports http/https/socks4/socks5.
        """
        normalized = self._normalize(proxy_str)
        if not normalized:
            return None

        # Determine scheme for mapping
        scheme_sep = normalized.find("://")
        scheme = normalized[:scheme_sep].lower()
        url = normalized

        # Map all schemes to both http and https entries to ensure use
        if scheme in ("http", "https"):
            return {"http": url, "https": url}
        elif scheme in ("socks4", "socks5"):
            # Requires 'requests[socks]' (PySocks) in the environment
            return {"http": url, "https": url}
        else:
            return None

    # -------------------------- Validation --------------------------

    def _test_single(self, proxy_raw: str, timeout: int = DEFAULT_TIMEOUT) -> Tuple[str, bool, float, str]:
        """
        Try a single proxy against TEST_URLS. Returns (proxy_raw, ok, latency_ms, reason).
        """
        proxies = self._parse_proxy(proxy_raw)
        if not proxies:
            return proxy_raw, False, 0.0, "unrecognized_format"

        start = time.perf_counter()
        for url in TEST_URLS:
            try:
                r = requests.get(url, proxies=proxies, timeout=timeout)
                if r.status_code == 200:
                    latency = (time.perf_counter() - start) * 1000.0
                    return proxy_raw, True, latency, "ok"
            except requests.RequestException as e:
                last_err = str(e)
                continue
        latency = (time.perf_counter() - start) * 1000.0
        return proxy_raw, False, latency, last_err if 'last_err' in locals() else "request_failed"

    def validate_all_proxies(self, timeout: int = DEFAULT_TIMEOUT):
        """
        Validate all currently loaded proxies. Returns (results_list, valid_count).
        - results_list: list of dicts with fields: proxy, ok, ms, reason
        - valid_count: number of valid proxies
        Side effects:
        - Updates self.valid_proxies
        - Prunes dead proxies from self.proxies
        - Saves live proxies to live_proxies.txt (overwrites)
        """
        with self.lock:
            to_check = list(self.proxies)

        results = []
        live = []

        for p in to_check:
            proxy_raw, ok, ms, reason = self._test_single(p, timeout=timeout)
            results.append({"proxy": proxy_raw, "ok": ok, "ms": round(ms, 1), "reason": reason})
            if ok:
                live.append(proxy_raw)

        with self.lock:
            self.valid_proxies = live
            # prune: keep only live in main pool
            self.proxies = list(live)
            self.last_check = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.save_config()

        # Save live proxies to disk so they persist
        try:
            with open("live_proxies.txt", "w", encoding="utf-8") as f:
                for p in live:
                    f.write(p + "\n")
        except Exception as e:
            print(f"Error saving live proxies: {e}")

        return results, len(live)

    def validate_and_remove_dead_proxies(self, timeout: int = DEFAULT_TIMEOUT):
        """
        Validate all proxies and remove dead ones automatically.
        Returns (valid_count, total_count)
        """
        with self.lock:
            to_check = list(self.proxies)
    
        live = []
        dead = []
        
        for p in to_check:
            proxy_raw, ok, ms, reason = self._test_single(p, timeout=timeout)
            if ok:
                live.append(proxy_raw)
            else:
                dead.append(proxy_raw)
                print(f"Removing dead proxy: {proxy_raw} - Reason: {reason}")
        
        with self.lock:
            self.valid_proxies = live
            self.proxies = list(live)
            self.last_check = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.save_config()
        
        # Save live proxies to disk
        try:
            with open("live_proxies.txt", "w", encoding="utf-8") as f:
                for p in live:
                    f.write(p + "\n")
        except Exception as e:
            print(f"Error saving live proxies: {e}")
        
        return len(live), len(to_check)

    # -------------------------- Accessors --------------------------

    def get_random_proxy(self) -> Optional[str]:
        """
        Return a random live proxy as a RAW string (same format as input),
        or None if none available.
        """
        with self.lock:
            if not self.valid_proxies:
                return None
            return random.choice(self.valid_proxies)

    def remove_proxy(self, proxy_raw: str):
        """Remove a proxy from both pools (if present)."""
        with self.lock:
            self.proxies = [p for p in self.proxies if p.strip() != proxy_raw.strip()]
            self.valid_proxies = [p for p in self.valid_proxies if p.strip() != proxy_raw.strip()]
            self.save_config()
    
    def get_status(self):
        with self.lock:
            return {
                "total": len(self.proxies),
                "valid": len(self.valid_proxies),
                "last_check": self.last_check,
                "valid_proxies": list(self.valid_proxies),
            }

    def add_proxy(self, proxy_str: str):
        """Add a single proxy to the pool"""
        with self.lock:
            if proxy_str not in self.proxies:
                self.proxies.append(proxy_str)
                self.save_config()
                return True
            return False

    def clear_all(self):
        """Clear all proxies"""
        with self.lock:
            self.proxies = []
            self.valid_proxies = []
            self.last_check = None
            self.save_config()
        
        # Also clear live_proxies.txt
        try:
            if os.path.exists("live_proxies.txt"):
                os.remove("live_proxies.txt")
        except:
            pass

    def export_live_proxies(self):
        """Export live proxies to a string"""
        with self.lock:
            return "\n".join(self.valid_proxies)


proxy_manager = ProxyManager()
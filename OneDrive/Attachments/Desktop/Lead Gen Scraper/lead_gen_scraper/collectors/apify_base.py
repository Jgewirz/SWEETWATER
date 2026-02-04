"""
Apify Base Collector - Wrapper for Apify actors
Provides common functionality for all Apify-based collectors
"""
from typing import Optional, List, Dict, Any
import asyncio
from apify_client import ApifyClient
from apify_client.clients import ActorClient

from ..lib.settings import settings
from .base import BaseCollector, CollectedCompany, CollectedContact


class ApifyCollector(BaseCollector):
    """Base class for Apify actor-based collectors"""

    SOURCE_SLUG: str = "apify"
    SOURCE_NAME: str = "Apify"
    ACTOR_ID: str = ""  # Override in subclasses
    DEFAULT_TIMEOUT_SECS: int = 300  # 5 minutes default

    def __init__(self, api_token: Optional[str] = None):
        super().__init__()
        self.api_token = api_token or settings.apify_api_token
        if not self.api_token:
            raise ValueError("Apify API token required. Set APIFY_API_TOKEN env var.")

        self.client = ApifyClient(self.api_token)

    async def run_actor(
        self,
        run_input: Dict[str, Any],
        actor_id: Optional[str] = None,
        timeout_secs: Optional[int] = None,
        memory_mbytes: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Run an Apify actor and return the results.
        This runs synchronously (blocking until completion).
        """
        actor_id = actor_id or self.ACTOR_ID
        if not actor_id:
            raise ValueError("No actor ID specified")

        timeout = timeout_secs or self.DEFAULT_TIMEOUT_SECS

        # Run actor synchronously
        run = self.client.actor(actor_id).call(
            run_input=run_input,
            timeout_secs=timeout,
            memory_mbytes=memory_mbytes,
        )

        # Get results from default dataset
        if run and run.get("defaultDatasetId"):
            items = self.client.dataset(run["defaultDatasetId"]).list_items().items
            return items or []

        return []

    async def run_actor_async(
        self,
        run_input: Dict[str, Any],
        actor_id: Optional[str] = None,
        timeout_secs: Optional[int] = None,
        poll_interval: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Run an Apify actor asynchronously (non-blocking).
        Polls for completion.
        """
        actor_id = actor_id or self.ACTOR_ID
        timeout = timeout_secs or self.DEFAULT_TIMEOUT_SECS

        # Start actor run
        run = self.client.actor(actor_id).start(run_input=run_input)
        run_id = run["id"]

        # Poll for completion
        elapsed = 0
        while elapsed < timeout:
            run_info = self.client.run(run_id).get()
            status = run_info.get("status")

            if status == "SUCCEEDED":
                if run_info.get("defaultDatasetId"):
                    items = self.client.dataset(
                        run_info["defaultDatasetId"]
                    ).list_items().items
                    return items or []
                return []

            if status in ("FAILED", "ABORTED", "TIMED-OUT"):
                raise RuntimeError(f"Actor run failed with status: {status}")

            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

        raise TimeoutError(f"Actor run timed out after {timeout} seconds")

    def get_run_info(self, run_id: str) -> Dict[str, Any]:
        """Get information about a specific run"""
        return self.client.run(run_id).get()

    def abort_run(self, run_id: str) -> Dict[str, Any]:
        """Abort a running actor"""
        return self.client.run(run_id).abort()

    async def search_companies(
        self,
        query: str,
        location: Optional[str] = None,
        max_results: int = 100,
        **kwargs,
    ) -> List[CollectedCompany]:
        """
        Default implementation - override in subclasses.
        """
        raise NotImplementedError("Subclasses must implement search_companies")

    def _parse_item(self, item: Dict[str, Any]) -> Optional[CollectedCompany]:
        """
        Parse a raw Apify result into CollectedCompany.
        Override in subclasses for source-specific parsing.
        """
        raise NotImplementedError("Subclasses must implement _parse_item")

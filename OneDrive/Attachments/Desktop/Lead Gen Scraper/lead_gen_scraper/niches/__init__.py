"""Niche configuration loader"""
from pathlib import Path
from typing import Dict, Any, Optional
import yaml


class NicheLoader:
    """Load and manage niche configurations from YAML files"""

    def __init__(self, niches_dir: Optional[Path] = None):
        self.niches_dir = niches_dir or Path(__file__).parent
        self._cache: Dict[str, Dict[str, Any]] = {}

    def load(self, slug: str) -> Optional[Dict[str, Any]]:
        """Load a niche configuration by slug"""
        if slug in self._cache:
            return self._cache[slug]

        yaml_file = self.niches_dir / f"{slug}.yaml"
        if not yaml_file.exists():
            return None

        with open(yaml_file) as f:
            config = yaml.safe_load(f)

        self._cache[slug] = config
        return config

    def load_all(self) -> Dict[str, Dict[str, Any]]:
        """Load all niche configurations"""
        niches = {}
        for yaml_file in self.niches_dir.glob("*.yaml"):
            slug = yaml_file.stem
            config = self.load(slug)
            if config:
                niches[slug] = config
        return niches

    def get_keywords(self, slug: str) -> list:
        """Get search keywords for a niche"""
        config = self.load(slug)
        if not config:
            return []
        return config.get("search", {}).get("keywords", [])

    def get_locations(self, slug: str) -> list:
        """Get target locations for a niche"""
        config = self.load(slug)
        if not config:
            return []
        return config.get("search", {}).get("locations", [])

    def get_scoring_weights(self, slug: str) -> dict:
        """Get scoring weights for a niche"""
        config = self.load(slug)
        if not config:
            return {}
        return config.get("scoring", {})


# Default loader instance
niche_loader = NicheLoader()

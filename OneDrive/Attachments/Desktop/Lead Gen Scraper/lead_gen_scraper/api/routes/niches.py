"""
Niches API endpoints - Manage niche configurations
"""
from typing import Optional, List
from pathlib import Path
import yaml
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ...lib.db import get_db, DatabasePool

router = APIRouter()


class NicheConfig(BaseModel):
    """Niche configuration model"""
    slug: str
    name: str
    description: Optional[str] = None
    search_keywords: List[str] = []
    excluded_keywords: List[str] = []
    business_types: List[str] = []
    target_roles: dict = {}
    locations: List[str] = []
    sources_config: dict = {}
    enrichment_config: dict = {}
    scoring_weights: dict = {}


@router.get("")
async def list_niches(
    active_only: bool = True,
    db: DatabasePool = Depends(get_db),
):
    """List all niches"""
    query = "SELECT * FROM lead_niches"
    if active_only:
        query += " WHERE is_active = true"
    query += " ORDER BY name"

    rows = await db.fetch(query)

    return {
        "niches": [
            {
                "id": str(row["id"]),
                "slug": row["slug"],
                "name": row["name"],
                "description": row["description"],
                "is_active": row["is_active"],
            }
            for row in rows
        ],
    }


@router.get("/{slug}")
async def get_niche(
    slug: str,
    db: DatabasePool = Depends(get_db),
):
    """Get niche configuration"""
    row = await db.fetchrow(
        "SELECT * FROM lead_niches WHERE slug = $1",
        slug,
    )

    if not row:
        raise HTTPException(status_code=404, detail="Niche not found")

    return {
        "id": str(row["id"]),
        "slug": row["slug"],
        "name": row["name"],
        "description": row["description"],
        "search_keywords": row["search_keywords"],
        "excluded_keywords": row["excluded_keywords"],
        "business_types": row["business_types"],
        "target_roles": row["target_roles"],
        "locations": row["locations"],
        "sources_config": row["sources_config"],
        "enrichment_config": row["enrichment_config"],
        "scoring_weights": row["scoring_weights"],
        "is_active": row["is_active"],
    }


@router.post("")
async def create_niche(
    niche: NicheConfig,
    db: DatabasePool = Depends(get_db),
):
    """Create a new niche"""
    # Check if slug exists
    existing = await db.fetchval(
        "SELECT id FROM lead_niches WHERE slug = $1",
        niche.slug,
    )
    if existing:
        raise HTTPException(status_code=400, detail="Niche slug already exists")

    niche_id = await db.fetchval(
        """
        INSERT INTO lead_niches (
            slug, name, description, search_keywords, excluded_keywords,
            business_types, target_roles, locations,
            sources_config, enrichment_config, scoring_weights
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
        RETURNING id
        """,
        niche.slug,
        niche.name,
        niche.description,
        niche.search_keywords,
        niche.excluded_keywords,
        niche.business_types,
        niche.target_roles,
        niche.locations,
        niche.sources_config,
        niche.enrichment_config,
        niche.scoring_weights,
    )

    return {"id": str(niche_id), "slug": niche.slug}


@router.put("/{slug}")
async def update_niche(
    slug: str,
    niche: NicheConfig,
    db: DatabasePool = Depends(get_db),
):
    """Update niche configuration"""
    result = await db.execute(
        """
        UPDATE lead_niches SET
            name = $2,
            description = $3,
            search_keywords = $4,
            excluded_keywords = $5,
            business_types = $6,
            target_roles = $7,
            locations = $8,
            sources_config = $9,
            enrichment_config = $10,
            scoring_weights = $11
        WHERE slug = $1
        """,
        slug,
        niche.name,
        niche.description,
        niche.search_keywords,
        niche.excluded_keywords,
        niche.business_types,
        niche.target_roles,
        niche.locations,
        niche.sources_config,
        niche.enrichment_config,
        niche.scoring_weights,
    )

    return {"slug": slug, "updated": True}


@router.post("/load-from-yaml")
async def load_niches_from_yaml(
    db: DatabasePool = Depends(get_db),
):
    """Load niches from YAML configuration files"""
    niches_dir = Path(__file__).parent.parent.parent / "niches"

    if not niches_dir.exists():
        raise HTTPException(status_code=404, detail="Niches directory not found")

    loaded = []
    for yaml_file in niches_dir.glob("*.yaml"):
        try:
            with open(yaml_file) as f:
                config = yaml.safe_load(f)

            # Upsert niche
            await db.execute(
                """
                INSERT INTO lead_niches (
                    slug, name, description, search_keywords, excluded_keywords,
                    business_types, target_roles, locations,
                    sources_config, enrichment_config, scoring_weights
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                ON CONFLICT (slug) DO UPDATE SET
                    name = EXCLUDED.name,
                    description = EXCLUDED.description,
                    search_keywords = EXCLUDED.search_keywords,
                    excluded_keywords = EXCLUDED.excluded_keywords,
                    business_types = EXCLUDED.business_types,
                    target_roles = EXCLUDED.target_roles,
                    locations = EXCLUDED.locations,
                    sources_config = EXCLUDED.sources_config,
                    enrichment_config = EXCLUDED.enrichment_config,
                    scoring_weights = EXCLUDED.scoring_weights
                """,
                config.get("slug"),
                config.get("name"),
                config.get("description"),
                config.get("search", {}).get("keywords", []),
                config.get("search", {}).get("excluded_keywords", []),
                config.get("search", {}).get("business_types", []),
                config.get("target_roles", {}),
                config.get("search", {}).get("locations", []),
                config.get("sources", {}),
                config.get("enrichment", {}),
                config.get("scoring", {}),
            )

            loaded.append(config.get("slug"))

        except Exception as e:
            print(f"Failed to load {yaml_file}: {e}")

    return {"loaded": loaded, "count": len(loaded)}

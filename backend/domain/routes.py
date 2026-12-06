"""Mount picture-book circulation, shape indexing and repair clearance APIs."""
from fastapi import APIRouter

from domain import binding_routes, catalog_routes

router = APIRouter()
router.include_router(catalog_routes.router)
router.include_router(binding_routes.router)

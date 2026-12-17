#创建相关接口的模块
from fastapi import APIRouter, Query
from fastapi.params import Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.infra.database import get_session
from app.modules.product.schemas import ProductResponse
from app.modules.product.service import ProductService
from decimal import Decimal
from typing import Annotated
router = APIRouter(prefix="/api/v1/products", tags=["product"])


async def get_product_service(session: AsyncSession = Depends(get_session)):
    service = ProductService(session)
    return service
@router.get("", response_model=list[ProductResponse])
async def list_products(
        category: str | None = None,
        service:AsyncSession =  Depends(get_product_service)
)->list[ProductResponse]:
    #具体业务查询，交给service

    product_list = await service.list_products(category)

    return product_list

@router.get("/candidates", response_model=list[ProductResponse])
async def list_candidates(
    categories: list[str] = Query(min_length=1),
    premium_min: Decimal | None = None,
    limit_per_category: int = 5,
    service: ProductService = Depends(get_product_service),
) -> list[ProductResponse]:
    return await service.list_candidates(
        categories=categories,
        premium_min=premium_min,
        limit_per_category=limit_per_category,
    )


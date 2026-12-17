#数据库相关操作的模块
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.product.models import Product


class ProductRepository:
    def __init__(self,session:AsyncSession):
        self.session:AsyncSession = session
    async def find_by_category(self,category:str)->list[Product]:
        conditions = [Product.status == "active"]
        if category:
            conditions.append(Product.category == category)
        result = await self.session.execute(
            select(Product)
            .where(*conditions)  #解包：把装载条件的数组进行解包
            .order_by(Product.id.desc())

        )
        return result.scalars().all()

    async def find_limited_by_category(
            self,
            category: str,
            premium_min: Decimal | None,
            limit: int,
    ) -> list[Product]:
        conditions = [
            Product.status == "active",
            Product.category == category,
        ]
        if premium_min is not None:
            conditions.append(Product.min_premium < premium_min)

        products = await self.session.scalars(
            select(Product)
            .where(*conditions)
            .order_by(
                Product.min_premium.asc().nullslast(),
                Product.id.asc(),
            )
            .limit(limit)
        )
        return products.all()
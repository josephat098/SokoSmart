# app/db/models.py
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (String, Numeric, Date, DateTime, ForeignKey,  # type: ignore[import-not-found]
                        CheckConstraint, UniqueConstraint, Index, func)
from sqlalchemy.orm import Mapped, mapped_column  # type: ignore[import-not-found]
from app.db.base import Base


class Market(Base):
    __tablename__ = "markets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    county: Mapped[str] = mapped_column(String(120), nullable=False)
    region: Mapped[str | None] = mapped_column(String(120))
    latitude: Mapped[float | None] = mapped_column()
    longitude: Mapped[float | None] = mapped_column()
    __table_args__ = (UniqueConstraint("name", "county", name="uq_market_name_county"),)


class Commodity(Base):
    __tablename__ = "commodities"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    category: Mapped[str | None] = mapped_column(String(80))
    standard_unit: Mapped[str] = mapped_column(String(50), nullable=False)


class MarketPrice(Base):
    __tablename__ = "market_prices"
    id: Mapped[int] = mapped_column(primary_key=True)
    market_id: Mapped[int] = mapped_column(ForeignKey("markets.id"))
    commodity_id: Mapped[int] = mapped_column(ForeignKey("commodities.id"))
    price_type: Mapped[str] = mapped_column(String(20), nullable=False)
    price_kes: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    date_recorded: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str | None] = mapped_column(String(120))
    __table_args__ = (
        CheckConstraint("price_type IN ('wholesale','retail')", name="ck_price_type"),
        UniqueConstraint("market_id", "commodity_id", "price_type", "date_recorded",
                         name="uq_price_obs"),
        Index("idx_mp_commodity_date", "commodity_id", "date_recorded"),
    )


class FarmInput(Base):
    __tablename__ = "farm_inputs"
    id: Mapped[int] = mapped_column(primary_key=True)
    input_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    unit: Mapped[str] = mapped_column(String(50), nullable=False)
    avg_price_kes: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    supplier_region: Mapped[str | None] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    __table_args__ = (
        CheckConstraint("category IN ('fertilizer','seed','pesticide','feed')",
                        name="ck_input_category"),
    )


class TransportRate(Base):
    __tablename__ = "transport_rates"
    id: Mapped[int] = mapped_column(primary_key=True)
    origin_region: Mapped[str] = mapped_column(String(120), nullable=False)
    destination_market_id: Mapped[int] = mapped_column(ForeignKey("markets.id"))
    estimated_cost_per_bag_kes: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    __table_args__ = (UniqueConstraint("origin_region", "destination_market_id",
                                       name="uq_transport_route"),)


class MarketLevy(Base):
    __tablename__ = "market_levies"
    id: Mapped[int] = mapped_column(primary_key=True)
    market_id: Mapped[int] = mapped_column(ForeignKey("markets.id"))
    levy_name: Mapped[str] = mapped_column(String(80), nullable=False)
    levy_kes_per_bag: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    __table_args__ = (UniqueConstraint("market_id", "levy_name", name="uq_levy"),)
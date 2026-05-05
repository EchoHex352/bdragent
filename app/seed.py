"""Seed Iron Trail Chevrolet demo data: leads + inventory."""
from __future__ import annotations

from datetime import datetime, timedelta

from app.database import session_scope
from app.models import (
    Channel,
    Communication,
    Direction,
    InventoryVehicle,
    Intent,
    Lead,
    LeadSource,
    LeadStatus,
)


SEED_INVENTORY = [
    {
        "stock_number": "IT24-S101",
        "vin": "1GCUYDED5RZ100123",
        "year": 2024,
        "model": "Silverado 1500",
        "trim": "LT Trail Boss",
        "body_style": "Crew Cab",
        "color_exterior": "Black",
        "mileage": 18,
        "price": 56_990.0,
        "is_new": True,
    },
    {
        "stock_number": "IT24-E202",
        "vin": "3GNAXUEG7RL200456",
        "year": 2024,
        "model": "Equinox",
        "trim": "RS",
        "body_style": "SUV",
        "color_exterior": "Riptide Blue",
        "mileage": 52,
        "price": 34_250.0,
        "is_new": True,
    },
    {
        "stock_number": "IT22-S303",
        "vin": "1GCUYGED1NZ555789",
        "year": 2022,
        "model": "Silverado 1500",
        "trim": "Custom",
        "body_style": "Double Cab",
        "color_exterior": "Summit White",
        "mileage": 41_200,
        "price": 38_995.0,
        "is_new": False,
    },
    {
        "stock_number": "IT24-T404",
        "vin": "KL77LJE25RC404404",
        "year": 2024,
        "model": "Trax",
        "trim": "LT",
        "body_style": "SUV",
        "color_exterior": "Cacti Green",
        "mileage": 8,
        "price": 24_780.0,
        "is_new": True,
    },
    {
        "stock_number": "IT23-T505",
        "vin": "1GNSKPKD2PR505505",
        "year": 2023,
        "model": "Tahoe",
        "trim": "Z71",
        "body_style": "SUV",
        "color_exterior": "Black",
        "mileage": 12_400,
        "price": 67_500.0,
        "is_new": False,
    },
]


SEED_LEADS = [
    {
        "first_name": "Brian",
        "last_name": "Schacht",
        "email": "brian.s@example.com",
        "phone": "+12185550101",
        "source": LeadSource.website,
        "status": LeadStatus.engaged,
        "intent": Intent.sales,
        "vehicle_of_interest": "2024 Silverado 1500 LT Trail Boss",
        "trade_in": "2019 Silverado 1500 LT, 78k mi",
        "notes": "Ref'd from website form. Asked about Z71 package and trade equity.",
        "tcpa_consent": True,
    },
    {
        "first_name": "Kayla",
        "last_name": "Anders",
        "email": "kayla.a@example.com",
        "phone": "+12185550102",
        "source": LeadSource.third_party,
        "status": LeadStatus.new,
        "intent": Intent.sales,
        "vehicle_of_interest": "Equinox RS",
        "tcpa_consent": True,
    },
    {
        "first_name": "Marcus",
        "last_name": "Holland",
        "email": "m.holland@example.com",
        "phone": "+12185550103",
        "source": LeadSource.repeat_customer,
        "status": LeadStatus.contacted,
        "intent": Intent.trade_in,
        "vehicle_of_interest": "2024 Silverado 1500",
        "trade_in": "2020 Silverado 1500 Custom, 64k mi",
        "notes": "In trade window per DMS. Equity ~$8.4k.",
        "tcpa_consent": True,
    },
    {
        "first_name": "Diane",
        "last_name": "Pearson",
        "email": "dpearson@example.com",
        "phone": "+12185550104",
        "source": LeadSource.service,
        "status": LeadStatus.new,
        "intent": Intent.service,
        "vehicle_of_interest": "2021 Trax — oil change due",
        "tcpa_consent": True,
    },
    {
        "first_name": "Jordan",
        "last_name": "Reyes",
        "email": "jreyes@example.com",
        "phone": "+12185550105",
        "source": LeadSource.website,
        "status": LeadStatus.appointment_set,
        "intent": Intent.sales,
        "vehicle_of_interest": "Tahoe Z71",
        "tcpa_consent": True,
    },
]


def seed_database() -> None:
    with session_scope() as db:
        if db.query(InventoryVehicle).count() == 0:
            for v in SEED_INVENTORY:
                db.add(InventoryVehicle(**v))

        if db.query(Lead).count() == 0:
            for data in SEED_LEADS:
                lead = Lead(**data)
                db.add(lead)
            db.flush()

            # A couple of historical communications so the dashboard isn't empty
            brian = db.query(Lead).filter_by(first_name="Brian").first()
            if brian:
                db.add(
                    Communication(
                        lead_id=brian.id,
                        channel=Channel.email,
                        direction=Direction.inbound,
                        subject="Interested in Trail Boss",
                        body="Saw the 2024 Silverado Trail Boss listed online. What's my trade worth on a 2019 LT?",
                        ai_generated=False,
                        created_at=datetime.utcnow() - timedelta(hours=3),
                    )
                )
                db.add(
                    Communication(
                        lead_id=brian.id,
                        channel=Channel.email,
                        direction=Direction.outbound,
                        subject="Brian, about that 2024 Silverado",
                        body=(
                            "Hi Brian — Riley here from the BDC team at Iron Trail "
                            "Chevrolet. We've got the Trail Boss on the lot and I "
                            "can pull a real number on your 2019. Thursday 5:30 or "
                            "Saturday 11am for a quick test drive?"
                        ),
                        ai_generated=True,
                        provider_status="sent",
                        created_at=datetime.utcnow() - timedelta(hours=2, minutes=45),
                    )
                )

            jordan = db.query(Lead).filter_by(first_name="Jordan").first()
            if jordan:
                db.add(
                    Communication(
                        lead_id=jordan.id,
                        channel=Channel.sms,
                        direction=Direction.outbound,
                        body="Confirming your Saturday 11am test drive of the Tahoe Z71 — see you at 2419 Hwy 169. — Riley, Iron Trail Chevy",
                        ai_generated=True,
                        provider_status="delivered",
                        created_at=datetime.utcnow() - timedelta(hours=20),
                    )
                )


if __name__ == "__main__":
    from app.database import init_db

    init_db()
    seed_database()
    print("Seeded.")

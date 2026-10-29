from sqlalchemy import Column, Integer, String, Float, Boolean, Date
from app.database import Base
from datetime import date

class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, default=date.today) # Corrected typo and default function
    raw_text = Column(String)
    clean_merchant = Column(String)
    amount = Column(Float)
    category = Column(String)
    is_recurring = Column(Boolean)

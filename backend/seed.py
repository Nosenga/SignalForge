from database import SessionLocal, Base, engine
from models import Strategy

Base.metadata.create_all(bind=engine)

db = SessionLocal()
for name in ["EMA_Cross", "EMA_Trend_H1", "EMA_Pullback_H1", "EMA_Trend_M15", "EMA_Pullback_M15", "SMC_Sweep_H1", "SMC_Sweep_M15"]:
    if not db.query(Strategy).filter(Strategy.name == name).first():
        db.add(Strategy(name=name, is_active=True))
        print(f"Seeded: {name}")
    else:
        print(f"Exists: {name}")
db.commit()
db.close()
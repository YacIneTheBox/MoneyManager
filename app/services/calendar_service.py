from datetime import date, datetime, timedelta
from pathlib import Path
from typing import List, Optional, Union
import uuid
from icalendar import Calendar, Event as ICalEvent
from sqlalchemy.orm import Session

from app import models
from app.schemas import UpcomingEvent

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_ICS_PATH = BASE_DIR / "my_calendar.ics"


class CalendarService:
    def __init__(self, ics_file_path: Union[str, Path] = DEFAULT_ICS_PATH):
        self.ics_file_path = Path(ics_file_path)

    def _read_ics(self) -> bytes:
        if not self.ics_file_path.exists():
            return b""
        return self.ics_file_path.read_bytes()

    def parse_all_ics_events(self) -> List[tuple[str, str, date, date]]:
        """
        Retourne la liste (uid, title, start_date, end_date) depuis le fichier .ics.
        """
        raw_data = self._read_ics()
        if not raw_data:
            return []

        cal = Calendar.from_ical(raw_data)
        results: List[tuple[str, str, date, date]] = []

        for component in cal.walk("VEVENT"):
            summary = str(component.get("summary", "")).strip()
            if not summary:
                continue

            dtstart_prop = component.get("dtstart")
            if not dtstart_prop:
                continue

            event_dt = dtstart_prop.dt
            if isinstance(event_dt, datetime):
                event_dt = event_dt.date()

            dtend_prop = component.get("dtend")
            event_end_dt = event_dt
            if dtend_prop:
                event_end_dt = dtend_prop.dt
                if isinstance(event_end_dt, datetime):
                    event_end_dt = event_end_dt.date()

            uid = str(component.get("uid", "")).strip() or f"{summary}-{event_dt.isoformat()}"
            results.append((uid, summary, event_dt, event_end_dt))

        return results

    def sync_ics_to_db(self, db: Session) -> None:
        """
        Importe les événements du fichier my_calendar.ics dans la table SQLite CalendarEvent
        s'ils n'y figurent pas encore.
        """
        ics_events = self.parse_all_ics_events()
        if not ics_events:
            return

        cached_costs = {
            row.event_title: row.estimated_cost
            for row in db.query(models.EventCostCache).all()
        }

        changed = False
        for uid, title, start_dt, _ in ics_events:
            existing = (
                db.query(models.CalendarEvent)
                .filter(
                    (models.CalendarEvent.uid == uid)
                    | (
                        (models.CalendarEvent.title == title)
                        & (models.CalendarEvent.date == start_dt)
                    )
                )
                .first()
            )
            if not existing:
                cost = float(cached_costs.get(title, 0.0))
                db.add(
                    models.CalendarEvent(
                        uid=uid,
                        title=title,
                        date=start_dt,
                        estimated_cost=cost,
                    )
                )
                changed = True

        if changed:
            db.commit()

    def export_db_to_ics(self, db: Session) -> None:
        """
        Synchronise tous les événements de la table SQLite CalendarEvent vers my_calendar.ics.
        """
        cal = Calendar()
        cal.add("prodid", "-//MoneyManager//Interactive Calendar//FR")
        cal.add("version", "2.0")
        cal.add("calscale", "GREGORIAN")

        all_events = (
            db.query(models.CalendarEvent)
            .order_by(models.CalendarEvent.date.asc(), models.CalendarEvent.id.asc())
            .all()
        )
        for ev in all_events:
            ical_ev = ICalEvent()
            ical_ev.add("uid", ev.uid or f"mm-{ev.id}-{uuid.uuid4().hex[:8]}@moneymanager.local")
            ical_ev.add("summary", ev.title)
            ical_ev.add("dtstart", ev.date)
            ical_ev.add("dtend", ev.date + timedelta(days=1))
            ical_ev.add("dtstamp", datetime.utcnow())
            cal.add_component(ical_ev)

        self.ics_file_path.write_bytes(cal.to_ical())

    def extract_month_events(
        self, reference_date: date, db: Optional[Session] = None
    ) -> list[UpcomingEvent]:
        if db is not None:
            self.sync_ics_to_db(db)
            rows = (
                db.query(models.CalendarEvent)
                .filter(models.CalendarEvent.date >= reference_date)
                .order_by(models.CalendarEvent.date.asc())
                .all()
            )
            return [
                UpcomingEvent(
                    id=r.id,
                    title=r.title,
                    date=r.date,
                    estimated_cost=round(float(r.estimated_cost), 2),
                )
                for r in rows
                if r.date.year == reference_date.year and r.date.month == reference_date.month
            ]

        extracted: list[UpcomingEvent] = []
        for _, summary, event_dt, event_end_dt in self.parse_all_ics_events():
            is_in_target_month = (
                event_dt.year == reference_date.year and event_dt.month == reference_date.month
            )
            is_upcoming_or_ongoing = event_dt >= reference_date or event_end_dt > reference_date
            if is_in_target_month and is_upcoming_or_ongoing:
                extracted.append(
                    UpcomingEvent(
                        title=summary,
                        date=event_dt,
                        estimated_cost=0.0,
                    )
                )

        extracted.sort(key=lambda e: e.date)
        return extracted

    def extract_cycle_events(
        self, start_date: date, end_date: date, db: Session
    ) -> list[UpcomingEvent]:
        """
        Retourne tous les événements compris dans la fenêtre [start_date, end_date].
        """
        self.sync_ics_to_db(db)
        rows = (
            db.query(models.CalendarEvent)
            .filter(
                models.CalendarEvent.date >= start_date,
                models.CalendarEvent.date <= end_date,
            )
            .order_by(models.CalendarEvent.date.asc(), models.CalendarEvent.id.asc())
            .all()
        )
        return [
            UpcomingEvent(
                id=r.id,
                title=r.title,
                date=r.date,
                estimated_cost=round(float(r.estimated_cost), 2),
            )
            for r in rows
        ]

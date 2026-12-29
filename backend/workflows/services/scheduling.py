
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.utils import timezone

from workflows.models import WorkflowSchedule


class WorkflowScheduleError(Exception):
    pass


def _get_schedule_timezone(schedule):
    try:
        return ZoneInfo(schedule.timezone)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
        raise WorkflowScheduleError(
            f"Invalid timezone: {schedule.timezone}"
        ) from exc


def _resolve_local_datetime(local_date, local_time, tz):
    naive = datetime.combine(local_date, local_time)

    for _ in range(181):
        candidate = naive.replace(tzinfo=tz, fold=0)

        round_trip = (
            candidate.astimezone(dt_timezone.utc)
            .astimezone(tz)
            .replace(tzinfo=None)
        )

        if round_trip == naive:
            return candidate

        naive += timedelta(minutes=1)

    raise WorkflowScheduleError(
        "Could not resolve local datetime because of timezone transition."
    )


def _get_monthly_day(year, month, requested_day):
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)

    last_day = (next_month - timedelta(days=1)).day
    return min(requested_day, last_day)


def calculate_next_run_at(schedule, after=None):
    after = after or timezone.now()

    if timezone.is_naive(after):
        raise WorkflowScheduleError(
            "The reference datetime must be timezone-aware."
        )

    if schedule.frequency == WorkflowSchedule.Frequency.ONCE:
        run_at = schedule.run_at

        if run_at is None or timezone.is_naive(run_at):
            raise WorkflowScheduleError(
                "A timezone-aware run_at is required for one-time schedules."
            )

        return run_at if run_at > after else None

    tz = _get_schedule_timezone(schedule)

    if schedule.local_time is None:
        raise WorkflowScheduleError(
            "local_time is required for recurring schedules."
        )

    local_after = after.astimezone(tz)
    start_date = schedule.start_date or local_after.date()

    if schedule.frequency == WorkflowSchedule.Frequency.WEEKLY:
        weekdays = schedule.weekdays

        if (
            not isinstance(weekdays, list)
            or not weekdays
            or any(type(day) is not int or day not in range(7) for day in weekdays)
        ):
            raise WorkflowScheduleError("Invalid weekdays configuration.")

        weekdays = set(weekdays)

    elif schedule.frequency == WorkflowSchedule.Frequency.MONTHLY:
        if (
            type(schedule.day_of_month) is not int
            or schedule.day_of_month not in range(1, 32)
        ):
            raise WorkflowScheduleError("Invalid day_of_month.")

    elif schedule.frequency != WorkflowSchedule.Frequency.DAILY:
        raise WorkflowScheduleError("Unsupported schedule frequency.")

    candidate_date = max(local_after.date(), start_date)

    for _ in range(366 * 8):
        if schedule.end_date and candidate_date > schedule.end_date:
            return None

        should_run = False

        if schedule.frequency == WorkflowSchedule.Frequency.DAILY:
            should_run = True

        elif schedule.frequency == WorkflowSchedule.Frequency.WEEKLY:
            should_run = candidate_date.weekday() in weekdays

        elif schedule.frequency == WorkflowSchedule.Frequency.MONTHLY:
            target_day = _get_monthly_day(
                candidate_date.year,
                candidate_date.month,
                schedule.day_of_month,
            )
            should_run = candidate_date.day == target_day

        if should_run:
            candidate = _resolve_local_datetime(
                candidate_date,
                schedule.local_time,
                tz,
            )

            if candidate > after:
                return candidate

        candidate_date += timedelta(days=1)

    return None


def initialize_schedule(schedule, save=True):
    next_run = calculate_next_run_at(schedule)

    schedule.next_run_at = next_run

    if next_run is None:
        schedule.is_active = False

    if save:
        schedule.save(
            update_fields=[
                "next_run_at",
                "is_active",
                "updated_at",
            ]
        )

    return next_run

package schedule

import (
	"fmt"
	"testing"
	"time"

	"cheapskate/internal/core/model"

	"pgregory.net/rapid"
)

func dailyCron(minute int) string {
	return fmt.Sprintf("%d %d * * *", minute%60, minute/60)
}

func checkDesired(t *rapid.T, group model.GroupSpec, now time.Time, loc *time.Location, want model.DesiredState) {
	t.Helper()
	got, err := ResolveDesired(group, now, loc)
	if err != nil || got != want {
		t.Fatalf("start=%q stop=%q now=%v local=%v: got %v, %v; want %v", group.StartCron, group.StopCron, now, now.In(loc), got, err, want)
	}
}

func TestDailyScheduleBoundaries(t *testing.T) {
	rapid.Check(t, func(t *rapid.T) {
		const day = 24 * 60
		start := rapid.IntRange(0, day-1).Draw(t, "start")
		duration := rapid.IntRange(1, day-1).Draw(t, "duration")
		offset := rapid.IntRange(-48, 56).Draw(t, "quarterHours")
		loc := time.FixedZone("local", offset*15*60)
		group := model.GroupSpec{Name: "dev", StartCron: dailyCron(start), StopCron: dailyCron((start + duration) % day)}
		begin := time.Date(2028, 2, 29, 0, start, 0, 0, loc).UTC()
		end := begin.Add(time.Duration(duration) * time.Minute)
		checkDesired(t, group, begin.Add(-time.Nanosecond), loc, model.DesiredStopped)
		checkDesired(t, group, begin, loc, model.DesiredRunning)
		checkDesired(t, group, begin.Add(time.Nanosecond), loc, model.DesiredRunning)
		checkDesired(t, group, end.Add(-time.Nanosecond), loc, model.DesiredRunning)
		checkDesired(t, group, end, loc, model.DesiredStopped)
		checkDesired(t, group, end.Add(time.Nanosecond), loc, model.DesiredStopped)
	})
}

func TestOvernightScheduleAtMonthEnd(t *testing.T) {
	rapid.Check(t, func(t *rapid.T) {
		year := rapid.IntRange(2000, 2100).Draw(t, "year")
		month := rapid.IntRange(1, 12).Draw(t, "month")
		start := rapid.IntRange(12*60, 24*60-1).Draw(t, "start")
		stop := rapid.IntRange(1, 12*60-1).Draw(t, "stop")
		group := model.GroupSpec{Name: "dev", StartCron: dailyCron(start), StopCron: dailyCron(stop)}
		midnight := time.Date(year, time.Month(month)+1, 1, 0, 0, 0, 0, time.UTC)
		checkDesired(t, group, midnight.Add(-time.Nanosecond), time.UTC, model.DesiredRunning)
		checkDesired(t, group, midnight, time.UTC, model.DesiredRunning)
		checkDesired(t, group, midnight.Add(time.Duration(stop)*time.Minute), time.UTC, model.DesiredStopped)
	})
}

func TestLeapDaySchedule(t *testing.T) {
	rapid.Check(t, func(t *rapid.T) {
		minute := rapid.IntRange(0, 59).Draw(t, "minute")
		group := model.GroupSpec{Name: "dev", StartCron: fmt.Sprintf("%d 0 29 2 *", minute), StopCron: "0 0 1 3 *"}
		for _, year := range []int{2000, 2027, 2028, 2100} {
			march := time.Date(year, 3, 1, 0, 0, 0, 0, time.UTC)
			want := model.DesiredStopped
			if year == 2000 || year == 2028 {
				want = model.DesiredRunning
			}
			checkDesired(t, group, march.Add(-time.Nanosecond), time.UTC, want)
			checkDesired(t, group, march, time.UTC, model.DesiredStopped)
		}
	})
}

func TestScheduleUsesConfiguredTimezone(t *testing.T) {
	loc, err := time.LoadLocation("America/New_York")
	if err != nil {
		t.Fatal(err)
	}
	rapid.Check(t, func(t *rapid.T) {
		day := rapid.IntRange(0, 365).Draw(t, "day")
		minute := rapid.IntRange(0, 1439).Draw(t, "minute")
		now := time.Date(2028, 1, 1+day, 0, minute, 0, 0, time.UTC)
		group := model.GroupSpec{Name: "dev", StartCron: "0 9 * * *", StopCron: "0 17 * * *"}
		want := model.DesiredStopped
		if hour := now.In(loc).Hour(); hour >= 9 && hour < 17 {
			want = model.DesiredRunning
		}
		checkDesired(t, group, now, loc, want)
		checkDesired(t, group, now.In(time.FixedZone("other", 20700)), loc, want)
	})
}

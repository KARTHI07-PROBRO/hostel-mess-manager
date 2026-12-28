-- Legacy responses retain unknown component scores and their original dates.
ALTER TABLE feedback ADD COLUMN taste INTEGER CHECK(taste BETWEEN 1 AND 5);
ALTER TABLE feedback ADD COLUMN quality INTEGER CHECK(quality BETWEEN 1 AND 5);
ALTER TABLE feedback ADD COLUMN quantity INTEGER CHECK(quantity BETWEEN 1 AND 5);
ALTER TABLE feedback ADD COLUMN hygiene INTEGER CHECK(hygiene BETWEEN 1 AND 5);
ALTER TABLE feedback ADD COLUMN category TEXT CHECK(category IN ('Excellent food','Taste improvement','Food quality','Serving quantity','Menu variety','Hygiene concern','Service timing','Other'));
ALTER TABLE feedback ADD COLUMN updated_at TEXT CHECK(datetime(updated_at)>=datetime(created_at));
CREATE TABLE predictions (
 prediction_id INTEGER PRIMARY KEY,
 menu_id INTEGER NOT NULL REFERENCES menu(menu_id),
 day TEXT NOT NULL CHECK(date(day,'+0 days') IS day),
 kind TEXT NOT NULL CHECK(kind IN ('Breakfast','Lunch','Dinner')),
 method TEXT NOT NULL CHECK(method IN ('Bookings','Simple average','Weighted average','No-show forecast','Ridge regression')),
 stamp TEXT NOT NULL CHECK(datetime(stamp) IS NOT NULL),
 cutoff TEXT NOT NULL CHECK(datetime(cutoff) IS NOT NULL),
 phase TEXT NOT NULL CHECK(phase IN ('Preliminary','Cutoff')),
 samples INTEGER NOT NULL CHECK(samples>=0),
 bookings INTEGER NOT NULL CHECK(bookings>=0),
 predicted INTEGER NOT NULL CHECK(predicted BETWEEN 0 AND 1000000000000),
 kg REAL NOT NULL CHECK(kg BETWEEN 0 AND 1e18),
 grams REAL NOT NULL CHECK(grams>0 AND grams<=1000000),
 buffer REAL NOT NULL CHECK(buffer BETWEEN 0 AND 100),
 model TEXT NOT NULL,
 CHECK(method NOT IN ('Bookings','No-show forecast') OR predicted<=bookings)
) STRICT;
CREATE INDEX prediction_meal ON predictions(menu_id,method,prediction_id);
CREATE TRIGGER prediction_update BEFORE UPDATE ON predictions BEGIN
 SELECT RAISE(ABORT,'Prediction snapshots are permanent');
END;
CREATE TRIGGER prediction_delete BEFORE DELETE ON predictions BEGIN
 SELECT RAISE(ABORT,'Prediction snapshots are permanent');
END;

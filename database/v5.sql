-- All new history is optional for earlier menus and measurements.
ALTER TABLE attendance ADD COLUMN eligible_at_service INTEGER CHECK(eligible_at_service=1);
ALTER TABLE menu ADD COLUMN cutoff_tracked INTEGER NOT NULL DEFAULT 0 CHECK(cutoff_tracked IN (0,1));
ALTER TABLE menu ADD COLUMN cutoff_count INTEGER CHECK(cutoff_count>=0);

-- Decimal strings retain calculation inputs without rounding to display precision.
ALTER TABLE food_preparation ADD COLUMN serving_grams TEXT;
ALTER TABLE food_preparation ADD COLUMN buffer_pct TEXT;
ALTER TABLE food_preparation ADD COLUMN base_kg TEXT;
ALTER TABLE food_preparation ADD COLUMN recommended_kg TEXT;
ALTER TABLE food_preparation ADD COLUMN estimate_source TEXT;
ALTER TABLE food_preparation ADD COLUMN estimated_at TEXT;
ALTER TABLE food_preparation ADD COLUMN remarks TEXT;
ALTER TABLE food_preparation ADD COLUMN difference_reason TEXT;
ALTER TABLE food_preparation ADD COLUMN recorded_by INTEGER REFERENCES users(user_id);
ALTER TABLE food_preparation ADD COLUMN revised_by INTEGER REFERENCES users(user_id);
ALTER TABLE food_preparation ADD COLUMN revised_at TEXT;
ALTER TABLE food_preparation ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;

CREATE TRIGGER preserve_estimate BEFORE UPDATE OF expected_count,serving_grams,buffer_pct,
    base_kg,recommended_kg,estimate_source,estimated_at,recorded_by,menu_id ON food_preparation
WHEN OLD.estimated_at IS NOT NULL
BEGIN
    SELECT RAISE(ABORT,'Preserve recorded estimate');
END;

ALTER TABLE food_wastage ADD COLUMN unserved_g INTEGER CHECK(unserved_g>=0);
ALTER TABLE food_wastage ADD COLUMN plate_g INTEGER CHECK(plate_g>=0);
ALTER TABLE food_wastage ADD COLUMN other_g INTEGER CHECK((other_g IS NULL OR other_g>=0) AND (
 (unserved_g IS NULL AND plate_g IS NULL AND other_g IS NULL) OR
 (unserved_g IS NOT NULL AND plate_g IS NOT NULL AND other_g IS NOT NULL
 AND unserved_g+plate_g+other_g=round(wasted_kg*1000)))) ;
ALTER TABLE food_wastage ADD COLUMN notes TEXT;
ALTER TABLE food_wastage ADD COLUMN basis_paise INTEGER CHECK(basis_paise BETWEEN 0 AND 1000000000);
ALTER TABLE food_wastage ADD COLUMN recorder INTEGER REFERENCES users(user_id);
ALTER TABLE food_wastage ADD COLUMN measured_at TEXT;
ALTER TABLE food_wastage ADD COLUMN updated_at TEXT;
ALTER TABLE food_wastage ADD COLUMN revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0);

UPDATE food_wastage SET basis_paise=(SELECT cost_per_kg_paise FROM food_preparation p
 WHERE p.preparation_id=food_wastage.preparation_id);
CREATE TRIGGER snapshot_cost AFTER INSERT ON food_wastage
BEGIN
 UPDATE food_wastage SET basis_paise=(SELECT cost_per_kg_paise FROM food_preparation
 WHERE preparation_id=NEW.preparation_id) WHERE waste_id=NEW.waste_id;
END;
CREATE TRIGGER lock_cost BEFORE UPDATE OF basis_paise ON food_wastage
WHEN OLD.basis_paise IS NOT NULL AND NEW.basis_paise IS NOT OLD.basis_paise
BEGIN
 SELECT RAISE(ABORT,'Historical cost is locked');
END;
CREATE TRIGGER lock_measurement BEFORE UPDATE OF preparation_id,recorder,measured_at,recorded_at,waste_id ON food_wastage
BEGIN
 SELECT RAISE(ABORT,'Original measurement identity is locked');
END;

CREATE TABLE waste_corrections(
 waste_id INTEGER NOT NULL REFERENCES food_wastage(waste_id),
 revision INTEGER NOT NULL,
 previous_values TEXT NOT NULL,
 updated_values TEXT NOT NULL,
 explanation TEXT NOT NULL CHECK(length(trim(explanation))>0),
 corrected_by INTEGER NOT NULL REFERENCES users(user_id),
 corrected_at TEXT NOT NULL,
 PRIMARY KEY(waste_id,revision)
) STRICT;
CREATE TRIGGER lock_audit BEFORE UPDATE ON waste_corrections
BEGIN
 SELECT RAISE(ABORT,'Cannot change correction history');
END;
CREATE TRIGGER retain_audit BEFORE DELETE ON waste_corrections
BEGIN
 SELECT RAISE(ABORT,'Cannot delete correction history');
END;
CREATE INDEX waste_reason ON food_wastage(reason);

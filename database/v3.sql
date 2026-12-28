ALTER TABLE menu ADD COLUMN serving_time TEXT;
ALTER TABLE menu ADD COLUMN service_end_time TEXT;
ALTER TABLE menu ADD COLUMN special_instructions TEXT;
ALTER TABLE menu ADD COLUMN dietary_information TEXT;
ALTER TABLE menu ADD COLUMN admin_notes TEXT;
ALTER TABLE menu ADD COLUMN cancellation_reason TEXT;
ALTER TABLE menu ADD COLUMN cancelled_at TEXT;
ALTER TABLE menu ADD COLUMN updated_at TEXT;
ALTER TABLE menu ADD COLUMN is_cancelled INTEGER NOT NULL DEFAULT 0 CHECK(is_cancelled IN (0,1));

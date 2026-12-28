-- All request boundaries are fixed-width UTC instants. Intervals are [open, close).
CREATE TABLE feedback_requests (
 request_id INTEGER PRIMARY KEY,
 menu_id INTEGER NOT NULL REFERENCES menu(menu_id),
 title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 120),
 instructions TEXT NOT NULL DEFAULT '' CHECK(length(instructions)<=500),
 opens_at TEXT NOT NULL CHECK(datetime(opens_at) IS NOT NULL),
 closes_at TEXT NOT NULL CHECK(datetime(closes_at) IS NOT NULL AND closes_at>opens_at),
 status TEXT NOT NULL CHECK(status IN ('Scheduled','Active','Closed','Cancelled','Expired')),
 created_by INTEGER NOT NULL REFERENCES users(user_id),
 created_at TEXT NOT NULL CHECK(datetime(created_at) IS NOT NULL)
) STRICT;
CREATE INDEX request_times ON feedback_requests(menu_id,opens_at,closes_at);
ALTER TABLE feedback ADD COLUMN request_id INTEGER REFERENCES feedback_requests(request_id);
CREATE INDEX request_answers ON feedback(request_id);
CREATE TRIGGER request_insert BEFORE INSERT ON feedback_requests
WHEN NEW.status IN ('Scheduled','Active') AND EXISTS (
 SELECT 1 FROM feedback_requests WHERE menu_id=NEW.menu_id AND status IN ('Scheduled','Active')
 AND opens_at<NEW.closes_at AND closes_at>NEW.opens_at)
BEGIN
 SELECT RAISE(ABORT,'Overlapping feedback request');
END;
CREATE TRIGGER request_change BEFORE UPDATE ON feedback_requests
WHEN NEW.status IN ('Scheduled','Active') AND EXISTS (
 SELECT 1 FROM feedback_requests WHERE menu_id=NEW.menu_id AND request_id<>OLD.request_id
 AND status IN ('Scheduled','Active') AND opens_at<NEW.closes_at AND closes_at>NEW.opens_at)
BEGIN
 SELECT RAISE(ABORT,'Overlapping feedback request');
END;
CREATE TRIGGER response_link BEFORE INSERT ON feedback
WHEN NEW.request_id IS NOT NULL AND NOT EXISTS (
 SELECT 1 FROM feedback_requests WHERE request_id=NEW.request_id AND menu_id=NEW.menu_id
 AND status IN ('Scheduled','Active') AND opens_at<=NEW.created_at AND NEW.created_at<closes_at)
BEGIN
 SELECT RAISE(ABORT,'Invalid feedback request');
END;
CREATE TRIGGER preserve_response_link BEFORE UPDATE OF student_id,menu_id,request_id,created_at ON feedback
BEGIN
 SELECT RAISE(ABORT,'Preserve feedback ownership and original request');
END;

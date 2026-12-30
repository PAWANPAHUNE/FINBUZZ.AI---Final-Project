-- When the work on a run began. Before that it waits in the line, and nobody could tell how long.
-- Older runs keep NULL: it was not written down for them.
ALTER TABLE runs ADD COLUMN started_at timestamptz;

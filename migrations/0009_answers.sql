-- A yes or no to a question of a run. Not the same as "Go on now": that also lets a provider that
-- was stopped to avoid a charge be used again.
ALTER TABLE runs DROP CONSTRAINT runs_wanted_check;
ALTER TABLE runs ADD CONSTRAINT runs_wanted_check CHECK (wanted IN ('resume', 'cancel', 'answered'));

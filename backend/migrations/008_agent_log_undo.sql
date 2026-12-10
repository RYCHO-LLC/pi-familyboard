-- Step 4.5 (approved by Ryan): what it takes to reverse an agent change, as JSON; NULL once undone or for
-- messages that changed nothing. "undo" reverses the newest row that still has one.
ALTER TABLE agent_log ADD COLUMN undo TEXT;

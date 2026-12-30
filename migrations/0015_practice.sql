-- Part 11: strategies and their versions, every try of one, and practice accounts with virtual money.

CREATE TABLE strategies (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    at timestamptz NOT NULL DEFAULT now(),
    -- Dropped from the lists. Its versions and tries stay: a try that is forgotten makes the next
    -- result look luckier than it is.
    is_gone boolean NOT NULL DEFAULT false,
    UNIQUE (tenant_id, id)
);
CREATE UNIQUE INDEX ON strategies (tenant_id, lower(name));

-- A version is never changed. The same rules are the same version.
CREATE TABLE strategy_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    strategy_id uuid NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    -- quant.spec.plain: the fields as texts. `digest` is the SHA-256 of exactly this.
    spec jsonb NOT NULL,
    digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
    made_by text NOT NULL CHECK (made_by IN ('you', 'designer', 'import', 'pivot', 'tune')),
    parent_id uuid,
    note text NOT NULL DEFAULT '' CHECK (length(note) <= 2000),
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, strategy_id, digest),
    UNIQUE (tenant_id, strategy_id, version),
    FOREIGN KEY (tenant_id, strategy_id) REFERENCES strategies (tenant_id, id) ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, parent_id) REFERENCES strategy_versions (tenant_id, id)
);

-- Every evaluation of any strategy, good or bad. The chance of luck is worked out from their number.
CREATE TABLE quant_tries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    -- The run and step that did it. A repeated step finds its own row and counts once.
    key text NOT NULL,
    -- Empty for a study without a strategy.
    version_id uuid,
    family text NOT NULL CHECK (length(family) BETWEEN 1 AND 120),
    kind text NOT NULL CHECK (kind IN
        ('test', 'walk', 'tune', 'contest', 'holdout', 'forward', 'study')),
    params jsonb NOT NULL DEFAULT '{}',
    -- The days whose results were seen, without a period that was held back.
    start_day date NOT NULL,
    end_day date NOT NULL,
    -- `sharpe_day` is the Sharpe ratio of one day, or null when it could not be worked out.
    summary jsonb NOT NULL,
    -- The daily returns, in the file store.
    returns_file text,
    run_id uuid,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, id),
    CHECK (start_day <= end_day),
    CHECK (version_id IS NOT NULL OR kind = 'study'),
    CHECK (kind = 'study' OR summary ? 'sharpe_day'),
    FOREIGN KEY (tenant_id, version_id) REFERENCES strategy_versions (tenant_id, id),
    FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE SET NULL (run_id)
);
CREATE INDEX ON quant_tries (tenant_id, family);
CREATE INDEX ON quant_tries (tenant_id, version_id);

-- The last part of the period, held back from every test. Fixed the first time.
CREATE TABLE quant_holdouts (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    strategy_id uuid NOT NULL,
    start_day date NOT NULL,
    end_day date NOT NULL,
    set_at timestamptz NOT NULL DEFAULT now(),
    CHECK (start_day <= end_day),
    PRIMARY KEY (tenant_id, strategy_id),
    FOREIGN KEY (tenant_id, strategy_id) REFERENCES strategies (tenant_id, id) ON DELETE CASCADE
);
CREATE TABLE quant_holdout_looks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    strategy_id uuid NOT NULL,
    version_id uuid NOT NULL,
    try_id bigint NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, try_id),
    FOREIGN KEY (tenant_id, strategy_id) REFERENCES quant_holdouts (tenant_id, strategy_id),
    FOREIGN KEY (tenant_id, version_id) REFERENCES strategy_versions (tenant_id, id),
    FOREIGN KEY (tenant_id, try_id) REFERENCES quant_tries (tenant_id, id)
);

-- Every trained model, with all that is needed to train it again.
CREATE TABLE quant_models (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    -- The run and step that made it, so that a repeated step does not save it twice.
    key text,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    kind text NOT NULL CHECK (length(kind) BETWEEN 1 AND 60),
    made_from jsonb NOT NULL,
    score jsonb NOT NULL,
    limits text NOT NULL CHECK (length(limits) BETWEEN 1 AND 4000),
    file_id uuid,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key)
);

CREATE TABLE practice_accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    key text NOT NULL,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    kind text NOT NULL CHECK (kind IN ('own', 'forward', 'contest')),
    opening_cash numeric NOT NULL CHECK (opening_cash > 0 AND opening_cash < 'Infinity'),
    opened_on date NOT NULL,
    is_closed boolean NOT NULL DEFAULT false,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, id, market)
);
CREATE UNIQUE INDEX ON practice_accounts (tenant_id, lower(name));

-- "This version may trade in this account until then, at most so much for each order." It rests on
-- a yes of a person to exactly these values: an approval of the action `practice.mandate`, already
-- used up, whose `given` holds account_id, version_id, ends_on and most_order_value.
CREATE TABLE practice_mandates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    account_id uuid NOT NULL,
    version_id uuid NOT NULL,
    approval_id uuid NOT NULL,
    ends_on date NOT NULL,
    most_order_value numeric NOT NULL
        CHECK (most_order_value > 0 AND most_order_value < 'Infinity'),
    is_ended boolean NOT NULL DEFAULT false,
    at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, id),
    UNIQUE (tenant_id, approval_id),
    FOREIGN KEY (tenant_id, account_id) REFERENCES practice_accounts (tenant_id, id),
    FOREIGN KEY (tenant_id, version_id) REFERENCES strategy_versions (tenant_id, id),
    FOREIGN KEY (tenant_id, approval_id) REFERENCES approvals (tenant_id, id)
);
CREATE INDEX ON practice_mandates (tenant_id, account_id) WHERE NOT is_ended;

CREATE FUNCTION guard_mandate() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF OLD.is_ended AND NOT NEW.is_ended THEN
            RAISE EXCEPTION 'a mandate that ended needs a new yes';
        END IF;
        RETURN NEW;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM approvals a WHERE a.id = NEW.approval_id AND a.tenant_id = NEW.tenant_id
            AND a.action = 'practice.mandate' AND a.status = 'used'
            AND a.given ->> 'account_id' = NEW.account_id::text
            AND a.given ->> 'version_id' = NEW.version_id::text
            AND a.given ->> 'ends_on' = NEW.ends_on::text
            AND (a.given ->> 'most_order_value')::numeric = NEW.most_order_value
    ) THEN
        RAISE EXCEPTION 'a mandate needs the yes of a person to exactly these values';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_mandate BEFORE INSERT OR UPDATE ON practice_mandates
    FOR EACH ROW EXECUTE FUNCTION guard_mandate();

-- An order never outlives a split or bonus of its share: its quantity and prices are in the shares
-- of its first day. The program lets it lapse on the evening before and places it again.
CREATE TABLE practice_orders (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    account_id uuid NOT NULL,
    -- One wish, one order: the same key twice finds the first row.
    key text NOT NULL,
    -- The strategy that placed it, under a mandate. Empty when a person placed it.
    version_id uuid,
    symbol text NOT NULL CHECK (length(symbol) BETWEEN 1 AND 40),
    market text NOT NULL CHECK (market IN ('IN', 'US')),
    segment text NOT NULL CHECK (segment IN ('delivery', 'future')),
    side text NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity bigint NOT NULL CHECK (quantity > 0),
    kind text NOT NULL CHECK (kind IN ('market', 'limit', 'stop')),
    limit_price numeric CHECK (limit_price > 0 AND limit_price < 'Infinity'),
    stop_price numeric CHECK (stop_price > 0 AND stop_price < 'Infinity'),
    placed_at timestamptz NOT NULL DEFAULT now(),
    first_day date NOT NULL,
    last_day date NOT NULL,
    state text NOT NULL DEFAULT 'open' CHECK (state IN
        ('open', 'partly', 'filled', 'cancelled', 'refused', 'lapsed')),
    reason text NOT NULL DEFAULT '' CHECK (length(reason) <= 1000),
    -- What the check before the trade said.
    gate jsonb NOT NULL DEFAULT '{}',
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, id),
    CHECK (first_day <= last_day),
    CHECK ((kind = 'limit') = (limit_price IS NOT NULL)),
    CHECK ((kind = 'stop') = (stop_price IS NOT NULL)),
    FOREIGN KEY (tenant_id, account_id, market)
        REFERENCES practice_accounts (tenant_id, id, market),
    FOREIGN KEY (tenant_id, version_id) REFERENCES strategy_versions (tenant_id, id)
);
CREATE INDEX ON practice_orders (tenant_id, account_id, state);

CREATE FUNCTION guard_practice_order() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state NOT IN ('open', 'refused') THEN
            RAISE EXCEPTION 'an order starts as open or refused';
        END IF;
        -- How much one order may be worth is checked by the program, which knows the price.
        IF NEW.version_id IS NOT NULL AND NEW.state = 'open' AND NOT EXISTS (
            SELECT 1 FROM practice_mandates m WHERE m.tenant_id = NEW.tenant_id
                AND m.account_id = NEW.account_id AND m.version_id = NEW.version_id
                AND NOT m.is_ended AND NEW.first_day <= m.ends_on
        ) THEN
            RAISE EXCEPTION 'an order of a strategy needs a mandate that still holds';
        END IF;
    ELSIF OLD.state IN ('filled', 'cancelled', 'refused', 'lapsed') AND NEW.state <> OLD.state THEN
        RAISE EXCEPTION 'an order that is % stays so', OLD.state;
    ELSIF OLD.state = 'partly' AND NEW.state IN ('open', 'refused') THEN
        RAISE EXCEPTION 'an order that was partly filled cannot be % again', NEW.state;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_practice_order BEFORE INSERT OR UPDATE ON practice_orders
    FOR EACH ROW EXECUTE FUNCTION guard_practice_order();

-- What an order got on one day.
CREATE TABLE practice_fills (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    order_id uuid NOT NULL,
    day date NOT NULL,
    quantity bigint NOT NULL CHECK (quantity > 0),
    price numeric NOT NULL CHECK (price > 0 AND price < 'Infinity'),
    charges jsonb NOT NULL DEFAULT '{}',
    charges_total numeric NOT NULL CHECK (charges_total >= 0 AND charges_total < 'Infinity'),
    -- The prices of the day it was filled against, and the source they came from.
    about jsonb NOT NULL DEFAULT '{}',
    UNIQUE (tenant_id, order_id, day),
    UNIQUE (tenant_id, id),
    FOREIGN KEY (tenant_id, order_id) REFERENCES practice_orders (tenant_id, id)
);

CREATE FUNCTION guard_practice_fill() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE wanted practice_orders; done numeric;
BEGIN
    -- Two fills of one order wait for each other, so together they are never more than the order.
    SELECT * INTO wanted FROM practice_orders WHERE id = NEW.order_id FOR UPDATE;
    SELECT COALESCE(sum(quantity), 0) INTO done FROM practice_fills WHERE order_id = NEW.order_id;
    IF done + NEW.quantity > wanted.quantity THEN
        RAISE EXCEPTION 'an order cannot get more than it asked for';
    END IF;
    IF NEW.day NOT BETWEEN wanted.first_day AND wanted.last_day THEN
        RAISE EXCEPTION 'an order cannot be filled outside its days';
    END IF;
    IF wanted.state IN ('refused', 'cancelled', 'lapsed') THEN
        RAISE EXCEPTION 'an order that is % cannot be filled', wanted.state;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_practice_fill BEFORE INSERT ON practice_fills
    FOR EACH ROW EXECUTE FUNCTION guard_practice_fill();

-- The cash of an account is the sum of `amount`: more than 0 comes in, less than 0 goes out.
CREATE TABLE practice_cash (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    account_id uuid NOT NULL,
    day date NOT NULL,
    kind text NOT NULL CHECK (kind IN
        ('opening', 'buy', 'sell', 'charge', 'dividend', 'added', 'taken', 'settled')),
    amount numeric NOT NULL,
    -- The first day on which it can buy something.
    usable_from date NOT NULL,
    key text NOT NULL,
    about jsonb NOT NULL DEFAULT '{}',
    UNIQUE (tenant_id, key),
    CHECK (abs(amount) < 'Infinity'),
    -- `settled` is the gain or loss of a future on one day, so it goes both ways.
    CHECK (CASE WHEN kind = 'settled' THEN true
                WHEN kind IN ('buy', 'charge', 'taken') THEN amount <= 0 ELSE amount >= 0 END),
    CHECK (usable_from >= day),
    FOREIGN KEY (tenant_id, account_id) REFERENCES practice_accounts (tenant_id, id)
);
CREATE INDEX ON practice_cash (tenant_id, account_id, day);

-- Splits, bonuses and dividends that were applied to an account, each once.
CREATE TABLE practice_actions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    account_id uuid NOT NULL,
    symbol text NOT NULL CHECK (length(symbol) BETWEEN 1 AND 40),
    ex_day date NOT NULL,
    kind text NOT NULL CHECK (kind IN ('split', 'bonus', 'dividend', 'rights', 'buyback')),
    -- As in data.contracts.Action: shares after for one before, or money for one share.
    value numeric NOT NULL CHECK (value > 0 AND value < 'Infinity'),
    key text NOT NULL,
    UNIQUE (tenant_id, key),
    FOREIGN KEY (tenant_id, account_id) REFERENCES practice_accounts (tenant_id, id)
);
CREATE INDEX ON practice_actions (tenant_id, account_id, symbol, ex_day);

-- A market day that is finished for this account. It is never worked a second time.
CREATE TABLE practice_days (
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    account_id uuid NOT NULL,
    day date NOT NULL,
    value numeric NOT NULL,
    cash numeric NOT NULL,
    at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, account_id, day),
    FOREIGN KEY (tenant_id, account_id) REFERENCES practice_accounts (tenant_id, id)
);

-- "Buy 10 TCS when this rule holds." On the first close on which it does, a person is asked.
CREATE TABLE practice_tickets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES auth.tenants ON DELETE CASCADE,
    account_id uuid NOT NULL,
    key text NOT NULL,
    -- A formula of quant.formula.
    condition text NOT NULL CHECK (length(condition) BETWEEN 1 AND 400),
    symbol text NOT NULL CHECK (length(symbol) BETWEEN 1 AND 40),
    segment text NOT NULL DEFAULT 'delivery' CHECK (segment IN ('delivery', 'future')),
    side text NOT NULL CHECK (side IN ('buy', 'sell')),
    quantity bigint NOT NULL CHECK (quantity > 0),
    kind text NOT NULL DEFAULT 'market' CHECK (kind IN ('market', 'limit', 'stop')),
    limit_price numeric CHECK (limit_price > 0 AND limit_price < 'Infinity'),
    stop_price numeric CHECK (stop_price > 0 AND stop_price < 'Infinity'),
    made_at timestamptz NOT NULL DEFAULT now(),
    -- The first market day that is looked at, and the last one. No last day: until it is cancelled.
    from_day date NOT NULL,
    ends_on date,
    state text NOT NULL DEFAULT 'waiting' CHECK (state IN
        ('waiting', 'asked', 'placed', 'refused', 'lapsed', 'cancelled')),
    reason text NOT NULL DEFAULT '' CHECK (length(reason) <= 1000),
    held_on date,
    approval_id uuid,
    order_id uuid,
    UNIQUE (tenant_id, key),
    UNIQUE (tenant_id, id),
    CHECK (ends_on IS NULL OR ends_on >= from_day),
    CHECK ((kind = 'limit') = (limit_price IS NOT NULL)),
    CHECK ((kind = 'stop') = (stop_price IS NOT NULL)),
    CHECK ((state = 'placed') = (order_id IS NOT NULL)),
    FOREIGN KEY (tenant_id, account_id) REFERENCES practice_accounts (tenant_id, id),
    FOREIGN KEY (tenant_id, approval_id) REFERENCES approvals (tenant_id, id),
    FOREIGN KEY (tenant_id, order_id) REFERENCES practice_orders (tenant_id, id)
);
CREATE INDEX ON practice_tickets (tenant_id, account_id, state);

-- Records that are only ever added to. A user who leaves takes them along: that delete comes from
-- the user's own row and not from a statement on this table.
CREATE FUNCTION only_added() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF pg_trigger_depth() > 1 THEN RETURN COALESCE(NEW, OLD); END IF;
    RAISE EXCEPTION 'rows of % are added, never changed or removed', TG_TABLE_NAME;
END $$;

DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['strategy_versions', 'quant_tries', 'quant_holdouts',
                                'quant_holdout_looks', 'practice_fills', 'practice_cash',
                                'practice_actions', 'practice_days'] LOOP
        EXECUTE format('CREATE TRIGGER only_added BEFORE UPDATE OR DELETE ON %I '
                       'FOR EACH ROW EXECUTE FUNCTION only_added()', name);
    END LOOP;
    FOREACH name IN ARRAY ARRAY['strategies', 'strategy_versions', 'quant_tries', 'quant_holdouts',
                                'quant_holdout_looks', 'quant_models', 'practice_accounts',
                                'practice_mandates', 'practice_orders', 'practice_fills',
                                'practice_cash', 'practice_actions', 'practice_days',
                                'practice_tickets'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('CREATE POLICY own_space ON %I USING (tenant_id = current_tenant()) '
                       'WITH CHECK (tenant_id = current_tenant())', name);
        EXECUTE format('GRANT SELECT ON %I TO finbuzz_app', name);
        EXECUTE format('GRANT INSERT ON %I TO finbuzz_worker', name);
    END LOOP;
END $$;
GRANT UPDATE (is_gone) ON strategies TO finbuzz_worker;
GRANT UPDATE (is_closed) ON practice_accounts TO finbuzz_worker;
GRANT UPDATE (is_ended) ON practice_mandates TO finbuzz_worker;
GRANT UPDATE (state, reason) ON practice_orders TO finbuzz_worker;
GRANT UPDATE (state, reason, held_on, approval_id, order_id) ON practice_tickets TO finbuzz_worker;

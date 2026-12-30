-- A new password, or only the end of every sign-in of this person. It needs a session that is open
-- now, and closes that one too: a copied cookie looks just like the right one.
CREATE FUNCTION auth.start_again(p_session bytea, p_password_hash text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = auth, pg_temp AS $$
DECLARE mine uuid; ended integer;
BEGIN
    SELECT user_id INTO mine FROM sessions WHERE token_hash = p_session AND expires_at > now();
    IF mine IS NULL THEN RAISE EXCEPTION 'this session is not open'; END IF;
    UPDATE users SET password_hash = COALESCE(p_password_hash, password_hash) WHERE id = mine;
    DELETE FROM sessions WHERE user_id = mine;
    GET DIAGNOSTICS ended = ROW_COUNT;
    RETURN ended;
END $$;
-- Checking a password takes a moment. Meanwhile it may have been changed to shut somebody out: the
-- lock on the account puts the two in order, and a sign-in with the old password opens nothing.
CREATE FUNCTION auth.sign_in(p_user uuid, p_password_hash text, p_token_hash bytea, p_life interval)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = auth, pg_temp AS $$
BEGIN
    PERFORM FROM users WHERE id = p_user AND password_hash = p_password_hash FOR SHARE;
    IF NOT FOUND THEN RETURN false; END IF;
    PERFORM open_session(p_user, p_token_hash, p_life);
    RETURN true;
END $$;
CREATE FUNCTION auth.count_sessions(p_user uuid) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = auth, pg_temp AS
$$ SELECT count(*) FROM sessions WHERE user_id = p_user AND expires_at > now() $$;
REVOKE ALL ON FUNCTION auth.start_again(bytea, text), auth.count_sessions(uuid),
    auth.sign_in(uuid, text, bytea, interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth.start_again(bytea, text), auth.count_sessions(uuid),
    auth.sign_in(uuid, text, bytea, interval) TO finbuzz_app;

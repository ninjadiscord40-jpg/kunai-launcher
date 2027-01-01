-- ============================================================
-- دوال الحسابات على أعمدة جدولك الحقيقية
-- pubg_accounts: id, email, password, is_active, claimed_by,
--                claimed_at, last_heartbeat, last_used_at
-- شغّله مرة واحدة في SQL Editor (آمن لو شغّلته تاني)
-- ============================================================

create or replace function check_key(p_key text)
returns boolean
language sql security definer stable
set search_path = public
as $$
    select exists (
        select 1 from pubg_settings s
         where s.key_hash = encode(sha256(convert_to(p_key, 'UTF8')), 'hex')
            or s.key_hash = p_key
    );
$$;

create or replace function list_accounts(p_key text)
returns table (id bigint, email text, status text, station text, last_heartbeat timestamptz)
language plpgsql security definer
set search_path = public
as $$
begin
    if not check_key(p_key) then
        raise exception 'invalid cafe key';
    end if;

    -- حرّر الحسابات اللي محطتها سكتت أكتر من 3 دقايق
    update pubg_accounts a
       set claimed_by = null, claimed_at = null, last_heartbeat = null
     where a.claimed_by is not null
       and a.last_heartbeat is not null
       and a.last_heartbeat < now() - interval '3 minutes';

    return query
        select a.id,
               a.email,
               case when a.claimed_by is null then 'available' else 'in_use' end,
               a.claimed_by,
               a.last_heartbeat
          from pubg_accounts a
         order by a.id;
end;
$$;

-- حجز حساب معيّن (اللي المستخدم اختاره من القائمة). مبيرجعش صف لو حد تاني سبقه.
create or replace function claim_account_by_id(p_id bigint, p_station text, p_key text)
returns table (id bigint, email text, password text)
language plpgsql security definer
set search_path = public
as $$
begin
    if not check_key(p_key) then
        raise exception 'invalid cafe key';
    end if;

    return query
        update pubg_accounts a
           set claimed_by = p_station, claimed_at = now(),
               last_heartbeat = now(), last_used_at = now()
         where a.id = p_id
           and a.is_active
           and (a.claimed_by is null
                or a.claimed_by = p_station
                or a.last_heartbeat < now() - interval '3 minutes')
        returning a.id, a.email, a.password;
end;
$$;

create or replace function add_account(p_email text, p_password text, p_key text)
returns bigint
language plpgsql security definer
set search_path = public
as $$
declare
    v_id bigint;
begin
    if not check_key(p_key) then
        raise exception 'invalid cafe key';
    end if;
    if coalesce(trim(p_email), '') = '' or coalesce(trim(p_password), '') = '' then
        raise exception 'email and password are required';
    end if;

    select a.id into v_id from pubg_accounts a
     where lower(a.email) = lower(trim(p_email)) limit 1;

    if v_id is null then
        insert into pubg_accounts (email, password, is_active)
        values (trim(p_email), trim(p_password), true)
        returning id into v_id;
    else
        update pubg_accounts a
           set password = trim(p_password), is_active = true
         where a.id = v_id;
    end if;

    return v_id;
end;
$$;

create or replace function update_account(p_id bigint, p_email text, p_password text, p_key text)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
    if not check_key(p_key) then
        raise exception 'invalid cafe key';
    end if;

    update pubg_accounts a
       set email = trim(p_email),
           password = trim(p_password)
     where a.id = p_id;
end;
$$;

create or replace function delete_account(p_id bigint, p_key text)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
    if not check_key(p_key) then
        raise exception 'invalid cafe key';
    end if;

    delete from pubg_accounts a
     where a.id = p_id
       and a.claimed_by is null;
end;
$$;

grant execute on function check_key(text) to anon, authenticated;
grant execute on function list_accounts(text) to anon, authenticated;
grant execute on function claim_account_by_id(bigint, text, text) to anon, authenticated;
grant execute on function add_account(text, text, text) to anon, authenticated;
grant execute on function update_account(bigint, text, text, text) to anon, authenticated;
grant execute on function delete_account(bigint, text) to anon, authenticated;

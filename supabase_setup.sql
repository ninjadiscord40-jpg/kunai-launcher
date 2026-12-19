-- ============================================================
-- إعداد قاعدة بيانات مبدّل حسابات ببجي
-- شغّل الملف ده كله مرة واحدة في: Supabase Dashboard -> SQL Editor
-- قبل التشغيل: غيّر كلمة CHANGE_ME_CAFE_KEY في آخر سطرين لكلمة سر خاصة بيك
-- وحط نفس الكلمة في السكريبت عند CAFE_KEY
-- ============================================================

-- 1) جدول الحسابات
create table if not exists pubg_accounts (
    id             bigint generated always as identity primary key,
    email          text not null,
    password       text not null,
    status         text not null default 'available',  -- available / in_use
    station        text,                               -- اسم الجهاز اللي حاجز الحساب
    claimed_at     timestamptz,
    last_heartbeat timestamptz,
    created_at     timestamptz not null default now()
);

-- 2) جدول الإعدادات (فيه كلمة سر الكافيه)
create table if not exists pubg_settings (
    key   text primary key,
    value text not null
);

-- 3) قفل الجداول: ممنوع أي حد يقرأها مباشرة بالـ anon key
alter table pubg_accounts enable row level security;
alter table pubg_settings enable row level security;
revoke all on pubg_accounts from anon, authenticated;
revoke all on pubg_settings from anon, authenticated;

-- 4) دالة التحقق من كلمة السر
create or replace function check_key(p_key text)
returns boolean
language plpgsql security definer
set search_path = public
as $$
begin
    return exists (select 1 from pubg_settings where key = 'cafe_key' and value = p_key);
end;
$$;

-- 5) حجز حساب فاضي لجهاز
create or replace function claim_account(p_station text, p_key text)
returns setof pubg_accounts
language plpgsql security definer
set search_path = public
as $$
declare
    v_id bigint;
begin
    if not check_key(p_key) then
        raise exception 'invalid key';
    end if;

    -- حرّر أي حساب جهازه مات من أكتر من 3 دقايق (نسي يقفل البرنامج)
    update pubg_accounts
       set status = 'available', station = null, claimed_at = null, last_heartbeat = null
     where status = 'in_use'
       and last_heartbeat < now() - interval '3 minutes';

    select id into v_id
      from pubg_accounts
     where status = 'available'
     order by id
     limit 1
     for update skip locked;

    if v_id is null then
        return;  -- مفيش حسابات فاضية
    end if;

    update pubg_accounts
       set status = 'in_use', station = p_station,
           claimed_at = now(), last_heartbeat = now()
     where id = v_id;

    return query select * from pubg_accounts where id = v_id;
end;
$$;

-- 6) نبضة "أنا لسه شغال"
create or replace function heartbeat(p_id bigint, p_station text, p_key text)
returns boolean
language plpgsql security definer
set search_path = public
as $$
begin
    if not check_key(p_key) then
        raise exception 'invalid key';
    end if;

    update pubg_accounts
       set last_heartbeat = now()
     where id = p_id and station = p_station and status = 'in_use';

    return found;
end;
$$;

-- 7) تحرير الحساب لما البرنامج يتقفل
create or replace function release_account(p_id bigint, p_station text, p_key text)
returns void
language plpgsql security definer
set search_path = public
as $$
begin
    if not check_key(p_key) then
        raise exception 'invalid key';
    end if;

    update pubg_accounts
       set status = 'available', station = null, claimed_at = null, last_heartbeat = null
     where id = p_id and station = p_station;
end;
$$;

-- 8) السماح للـ anon key باستخدام الدوال فقط
grant execute on function claim_account(text, text) to anon, authenticated;
grant execute on function heartbeat(bigint, text, text) to anon, authenticated;
grant execute on function release_account(bigint, text, text) to anon, authenticated;

-- 9) كلمة سر الكافيه - غيّرها قبل التشغيل!!
insert into pubg_settings (key, value) values ('cafe_key', 'CHANGE_ME_CAFE_KEY')
on conflict (key) do update set value = excluded.value;

-- mw.ustring: Scribunto's pure-Lua ustring library, with fast paths.
--
-- On a wiki, Scribunto runs mw.ustring with PHP.  We use its pure-Lua
-- fallback (ustring/ustring.lua), which is much slower: len(), sub(), find(),
-- match() and gsub() decode the whole string into a table of code points on
-- every call, patterns using character classes run on a pattern matcher
-- written in Lua, and gsub()/match() check on every call whether the pattern
-- is simple enough for the string library.
--
-- This module returns a copy of that library where some calls use Lua's
-- string library directly, when that gives the same results:
--
-- * ASCII text: characters are bytes.  len(), sub(), upper() and lower() use
--   string functions.  find(), match() and gsub() too, when the pattern is
--   also ASCII and only uses classes that mean the same for ASCII characters
--   in both libraries (%p does not: string's also includes symbols like $+<=>^`|~).
-- * Literal patterns (no magic character once %-escapes are removed), with
--   gsub(): UTF-8 being self-synchronizing, matching them byte by byte finds
--   the same occurrences in any UTF-8 text.
-- * mw.text.trim() with its default charset: only ASCII whitespace around an
--   anchored (.-), so the bytes in between are kept as they are.
--
-- Anything else, including an error from the string library, falls back to
-- the original functions.  The original library, still available with
-- require("ustring:ustring"), is not modified.

local S = string
local floor = math.floor
local pcall = pcall
local select = select
local type = type
local unpack = unpack

local slow = require("ustring:ustring")

local ustring = {}
for k, v in pairs(slow) do
    ustring[k] = v
end

local function pack(...)
    return { n = select("#", ...), ... }
end

-- A string, with only ASCII characters, that the original checks accept
local function is_ascii(s)
    return type(s) == "string" and S.len(s) <= ustring.maxStringLength
        and not S.find(s, "[\128-\255]")
end

local function is_int_or_nil(v)
    return v == nil or (type(v) == "number" and v == floor(v))
end

-- Whether a pattern can be given to the string library for ASCII text:
-- * ASCII only
-- * no %p/%P (punctuation for ustring, punctuation and symbols for string),
--   no %f/%F/%z/%Z
-- * balanced captures: Lua 5.1 accepts unclosed ones that ustring rejects
local ascii_pattern_cache = {}
local function is_ascii_pattern(p)
    local ok = ascii_pattern_cache[p]
    if ok ~= nil then
        return ok
    end
    ok = type(p) == "string" and S.len(p) <= ustring.maxPatternLength
        and not S.find(p, "[\128-\255]") and not S.find(p, "%%[pPfFzZ]")
    if ok then
        local depth, i, l = 0, 1, S.len(p)
        while i <= l do
            local c = S.sub(p, i, i)
            if c == "%" then
                i = i + 1
            elseif c == "[" then
                i = i + 1
                if S.sub(p, i, i) == "^" then i = i + 1 end
                if S.sub(p, i, i) == "]" then i = i + 1 end
                while i <= l and S.sub(p, i, i) ~= "]" do
                    if S.sub(p, i, i) == "%" then i = i + 1 end
                    i = i + 1
                end
                if i > l then
                    ok = false
                    break
                end
            elseif c == "(" then
                depth = depth + 1
            elseif c == ")" then
                depth = depth - 1
                if depth < 0 then
                    ok = false
                    break
                end
            end
            i = i + 1
        end
        ok = ok and depth == 0
    end
    ascii_pattern_cache[p] = ok
    return ok
end

-- Like ustring's patternIsSimple(): string.gsub() also matches the empty
-- string at the very end of the text, ustring.gsub() does not
local matches_empty_cache = {}
local function matches_empty(p)
    local r = matches_empty_cache[p]
    if r == nil then
        local ok, found = pcall(S.find, "", p)
        r = not ok or found ~= nil
        matches_empty_cache[p] = r
    end
    return r
end

-- A pattern without any magic character once %-escapes are removed
local literal_cache = {}
local function is_literal(p)
    local r = literal_cache[p]
    if r == nil then
        r = type(p) == "string" and p ~= ""
            and S.len(p) <= ustring.maxPatternLength
            and not S.find(S.gsub(p, "%%[^%w]", ""), "[%^%$%(%)%%%.%[%]%*%+%-%?]")
        literal_cache[p] = r
    end
    return r
end

-- The pattern of mw.text.trim() with its default charset
local TRIM = "^[\r\n\t\f ]*(.-)[\r\n\t\f ]*$"

-- The starting position of find() and match(): ustring's own fast path
-- ignores negative ones, keep them for the original functions
local function is_simple_init(s, init)
    return init == nil
        or (is_int_or_nil(init) and init >= 1 and init <= S.len(s) + 1)
end

function ustring.len(s)
    if is_ascii(s) then
        return S.len(s)
    end
    return slow.len(s)
end

function ustring.sub(s, i, j)
    if is_ascii(s) and is_int_or_nil(i) and is_int_or_nil(j) then
        local l = S.len(s)
        i = i or 1
        if i < 0 then i = l + i + 1 end
        j = j or -1
        if j < 0 then j = l + j + 1 end
        if j < i then
            return ""
        end
        if i < 1 then i = 1 elseif i > l + 1 then i = l + 1 end
        if j < 1 then j = 1 elseif j > l + 1 then j = l + 1 end
        return S.sub(s, i, j)
    end
    return slow.sub(s, i, j)
end

function ustring.upper(s)
    if is_ascii(s) then
        return S.upper(s)
    end
    return slow.upper(s)
end

function ustring.lower(s)
    if is_ascii(s) then
        return S.lower(s)
    end
    return slow.lower(s)
end

function ustring.find(s, pattern, init, plain)
    if is_ascii(s) and is_ascii_pattern(pattern) and is_simple_init(s, init)
        and (plain == nil or type(plain) == "boolean") then
        local ret = pack(pcall(S.find, s, pattern, init, plain))
        if ret[1] then
            return unpack(ret, 2, ret.n)
        end
    end
    return slow.find(s, pattern, init, plain)
end

function ustring.match(s, pattern, init)
    if is_ascii(s) and is_ascii_pattern(pattern) and is_simple_init(s, init) then
        local ret = pack(pcall(S.match, s, pattern, init))
        if ret[1] then
            return unpack(ret, 2, ret.n)
        end
    end
    return slow.match(s, pattern, init)
end

-- string.gsub() keeps the match when a function or table replacement gives
-- false, ustring.gsub() raises an error (except for its own simple patterns):
-- raise one too, so that the original function is called
local function check_value(v)
    if v == false then
        error("invalid replacement value (a boolean)")
    end
    return v
end

local function checked_repl(repl)
    local t = type(repl)
    if t == "function" then
        return function(...)
            return check_value(repl(...))
        end
    elseif t == "table" then
        return function(key)
            return check_value(repl[key])
        end
    end
    return repl
end

function ustring.gsub(s, pattern, repl, n)
    if is_int_or_nil(n) then
        if (is_ascii(s) and is_ascii_pattern(pattern) and not matches_empty(pattern))
            or (type(s) == "string" and S.len(s) <= ustring.maxStringLength
                and (pattern == TRIM or is_literal(pattern))) then
            local ok, ret, count =
                pcall(S.gsub, s, pattern, checked_repl(repl), n)
            if ok then
                return ret, count
            end
        end
    end
    return slow.gsub(s, pattern, repl, n)
end

return ustring

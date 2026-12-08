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
-- Otherwise, find(), match(), gmatch() and gsub() run with Python's regex
-- module (ustring_regex.py), like Scribunto on a wiki runs them with PHP's
-- PCRE functions: the pure-Lua pattern matcher is slow on long strings.
--
-- The results of gsub() on short strings with a string replacement are kept:
-- modules often run the same calls again, on every page, and a call to Python
-- costs more than the lookup.  For example, [ZH] Module:Cmn-pron runs a gsub()
-- with a non-ASCII pattern on each of the 520 entries of its data table,
-- several times per {{zh-pron}}.
--
-- Anything else, including an error from the string library or from Python,
-- falls back to the original functions.  The original library, still
-- available with require("ustring:ustring"), is not modified.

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

-- Whether find(), match(), gmatch() and gsub() can be called in Python.
-- The Python functions are set after this module is loaded.
local function python_args(s, pattern)
    return type(s) == "string" and type(pattern) == "string"
        and S.len(s) <= ustring.maxStringLength
        and S.len(pattern) <= ustring.maxPatternLength
end

-- A Python function failed: raise the error when PCRE would have, otherwise
-- the original function is called
local function python_failed(err)
    local msg = tostring(err)
    if S.find(msg, "PCRE backtrack limit reached", 1, true) then
        error(msg, 3)
    end
end

-- The result of gsub() with a function or table replacement, from the
-- matches found in Python (ustring_gsub_matches() in ustring_regex.py)
local function gsub_values(t, repl, is_function)
    local k = t[1]
    local last = #t
    local out = {}
    local count = 0
    local i = 2
    while i < last do
        local whole = t[i + 1]
        out[#out + 1] = t[i]
        local v
        if is_function then
            if k == 0 then
                v = repl(whole)
            else
                v = repl(unpack(t, i + 2, i + 1 + k))
            end
        else
            v = repl[k == 0 and whole or t[i + 2]]
        end
        if v == nil then
            v = whole
        else
            local tv = type(v)
            if tv ~= "string" and tv ~= "number" then
                error("invalid replacement value (a " .. tv .. ")", 3)
            end
        end
        out[#out + 1] = v
        count = count + 1
        i = i + 2 + k
    end
    out[#out + 1] = t[last]
    return table.concat(out), count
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
    local py = mw_ustring_find_python
    if py and python_args(s, pattern) and is_int_or_nil(init)
        and (plain == nil or type(plain) == "boolean") then
        local ret = pack(pcall(py, s, pattern, init, plain))
        if ret[1] then
            return unpack(ret, 2, ret.n)
        end
        python_failed(ret[2])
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
    local py = mw_ustring_match_python
    if py and python_args(s, pattern) and is_int_or_nil(init) then
        local ret = pack(pcall(py, s, pattern, init))
        if ret[1] then
            return unpack(ret, 2, ret.n)
        end
        python_failed(ret[2])
    end
    return slow.match(s, pattern, init)
end

function ustring.gmatch(s, pattern)
    local py = mw_ustring_gmatch_python
    if py and python_args(s, pattern) then
        local ok, t = pcall(py, s, pattern)
        if ok then
            local k = t[1]
            local i, last = 2, #t
            return function()
                if i > last then
                    return nil
                end
                local j = i
                i = i + k
                return unpack(t, j, i - 1)
            end
        end
        python_failed(t)
    end
    return slow.gmatch(s, pattern)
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

-- Results of gsub() with a string replacement, by pattern, replacement and
-- string: nested tables, so that no key needs to be built.  Emptied when full.
-- Errors are not kept.
local GSUB_CACHE_SIZE = 2000
local GSUB_MAX_LENGTH = 256
local gsub_cache, gsub_cache_size = {}, 0

local function gsub_cache_put(s, pattern, repl, ret, count)
    if gsub_cache_size >= GSUB_CACHE_SIZE then
        gsub_cache, gsub_cache_size = {}, 0
    end
    local by_repl = gsub_cache[pattern]
    if not by_repl then
        by_repl = {}
        gsub_cache[pattern] = by_repl
    end
    local by_s = by_repl[repl]
    if not by_s then
        by_s = {}
        by_repl[repl] = by_s
    end
    by_s[s] = { ret, count }
    gsub_cache_size = gsub_cache_size + 1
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
    if is_int_or_nil(n) and python_args(s, pattern) then
        local tr = type(repl)
        if tr == "string" or tr == "number" then
            repl = tostring(repl)
            local cached = n == nil and S.len(s) <= GSUB_MAX_LENGTH
            if cached then
                local by_repl = gsub_cache[pattern]
                local by_s = by_repl and by_repl[repl]
                local r = by_s and by_s[s]
                if r then
                    return r[1], r[2]
                end
            end
            local py = mw_ustring_gsub_python
            if py then
                local ok, ret, count = pcall(py, s, pattern, repl, n)
                if ok then
                    if cached then
                        gsub_cache_put(s, pattern, repl, ret, count)
                    end
                    return ret, count
                end
                python_failed(ret)
            end
        elseif tr == "function" or tr == "table" then
            local py = mw_ustring_gsub_matches_python
            if py then
                local ok, t = pcall(py, s, pattern, n)
                if ok then
                    return gsub_values(t, repl, tr == "function")
                end
                python_failed(t)
            end
        end
    end
    return slow.gsub(s, pattern, repl, n)
end

return ustring

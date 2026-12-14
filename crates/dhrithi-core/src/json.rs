//! The v1 wire profile: a strict JSON reader, the canonical serializer and the content digest.
//!
//! The profile admits objects, arrays, ASCII strings, booleans, null and safe integers
//! (|n| <= 9,007,199,254,740,991). The reader rejects duplicate keys, numbers with a fraction or
//! exponent, non-ASCII characters (raw or `\u` escaped), unsafe integers, documents over a size
//! bound and nesting over a depth bound. Each rejection carries a stable [`Code`] and the JSON
//! path of the offending value.
//!
//! Canonical form: compact separators, object keys sorted by byte value, arrays in their order,
//! strings escaped the way a standard-library `json.dumps(..., ensure_ascii=True)` escapes them.
//! The digest is the lowercase hex SHA-256 of the canonical bytes.

use crate::error::{Code, Error, Result};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fmt::Write as _;

/// The largest integer magnitude the profile admits (2^53 - 1).
pub const MAX_SAFE_INTEGER: i64 = 9_007_199_254_740_991;

/// A JSON value inside the wire profile.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Value {
    /// `null`
    Null,
    /// `true` / `false`
    Bool(bool),
    /// A safe integer.
    Int(i64),
    /// An ASCII string.
    Str(String),
    /// An array, order preserved.
    Array(Vec<Value>),
    /// An object; keys are unique and kept sorted.
    Object(BTreeMap<String, Value>),
}

impl Value {
    /// The object map, if this is an object.
    pub fn as_object(&self) -> Option<&BTreeMap<String, Value>> {
        match self {
            Value::Object(m) => Some(m),
            _ => None,
        }
    }
    /// The string, if this is a string.
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Value::Str(s) => Some(s),
            _ => None,
        }
    }
    /// The integer, if this is an integer.
    pub fn as_int(&self) -> Option<i64> {
        match self {
            Value::Int(n) => Some(*n),
            _ => None,
        }
    }
    /// The array, if this is an array.
    pub fn as_array(&self) -> Option<&[Value]> {
        match self {
            Value::Array(a) => Some(a),
            _ => None,
        }
    }
    /// Field lookup on an object (None for a non-object or a missing key).
    pub fn get(&self, key: &str) -> Option<&Value> {
        self.as_object().and_then(|m| m.get(key))
    }
    /// The JSON type name used in messages.
    pub fn type_name(&self) -> &'static str {
        match self {
            Value::Null => "null",
            Value::Bool(_) => "boolean",
            Value::Int(_) => "integer",
            Value::Str(_) => "string",
            Value::Array(_) => "array",
            Value::Object(_) => "object",
        }
    }
}

/// Convenience constructors for building output documents.
impl From<&str> for Value {
    fn from(s: &str) -> Self {
        Value::Str(s.to_owned())
    }
}
impl From<String> for Value {
    fn from(s: String) -> Self {
        Value::Str(s)
    }
}
impl From<bool> for Value {
    fn from(b: bool) -> Self {
        Value::Bool(b)
    }
}
impl From<i64> for Value {
    fn from(n: i64) -> Self {
        Value::Int(n)
    }
}
impl From<u64> for Value {
    fn from(n: u64) -> Self {
        Value::Int(i64::try_from(n).unwrap_or(i64::MAX))
    }
}
impl From<usize> for Value {
    fn from(n: usize) -> Self {
        Value::Int(i64::try_from(n).unwrap_or(i64::MAX))
    }
}
impl<T: Into<Value>> From<Option<T>> for Value {
    fn from(o: Option<T>) -> Self {
        o.map_or(Value::Null, Into::into)
    }
}
impl<T: Into<Value>> From<Vec<T>> for Value {
    fn from(v: Vec<T>) -> Self {
        Value::Array(v.into_iter().map(Into::into).collect())
    }
}

/// Build an object from `(key, value)` pairs.
pub fn obj<const N: usize>(pairs: [(&str, Value); N]) -> Value {
    Value::Object(pairs.into_iter().map(|(k, v)| (k.to_owned(), v)).collect())
}

/// Reader bounds.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Limits {
    /// Largest accepted document, in bytes.
    pub max_bytes: usize,
    /// Deepest accepted nesting of arrays and objects.
    pub max_depth: usize,
}

impl Limits {
    /// Bound for one wire record (bundle, receipt, decision): 1 MiB, depth 32.
    pub const RECORD: Limits = Limits {
        max_bytes: 1 << 20,
        max_depth: 32,
    };
    /// Bound for a batch argument (a list of events, a conformance input): 16 MiB, depth 32.
    pub const BATCH: Limits = Limits {
        max_bytes: 16 << 20,
        max_depth: 32,
    };
}

impl Default for Limits {
    fn default() -> Self {
        Limits::RECORD
    }
}

/// Parse `text` strictly under the default record limits.
pub fn parse(text: &str) -> Result<Value> {
    parse_with(text, Limits::RECORD)
}

/// Parse `text` strictly under `limits`.
pub fn parse_with(text: &str, limits: Limits) -> Result<Value> {
    if text.len() > limits.max_bytes {
        return Err(too_large(text.len() as u64, limits));
    }
    let mut p = Parser {
        b: text.as_bytes(),
        i: 0,
        limits,
        path: Vec::new(),
    };
    p.ws();
    let v = p.value(0)?;
    p.ws();
    if p.i != p.b.len() {
        return Err(p.err(Code::InvalidJson, "unexpected data after the document"));
    }
    Ok(v)
}

/// One step of the path to the value being read. A key is kept as the byte offset of its opening
/// quote in the input and decoded only when an error message needs it, so the success path never
/// copies a key for the path.
enum Seg {
    Key(usize),
    Index(usize),
}

struct Parser<'a> {
    b: &'a [u8],
    i: usize,
    limits: Limits,
    path: Vec<Seg>,
}

/// Decode the (already validated) string token starting at `at` in `b`.
fn decode_key_at(b: &[u8], at: usize) -> String {
    let mut p = Parser {
        b,
        i: at,
        limits: Limits::BATCH,
        path: Vec::new(),
    };
    p.string().unwrap_or_default()
}

/// Render a path stack as `$.a[0].b`.
fn render_path(b: &[u8], path: &[Seg]) -> String {
    let mut s = String::from("$");
    for seg in path {
        match seg {
            Seg::Key(at) => {
                s.push('.');
                s.push_str(&decode_key_at(b, *at));
            }
            Seg::Index(i) => {
                let _ = write!(s, "[{i}]");
            }
        }
    }
    s
}

/// Length of the leading run of plain bytes (and DEL too when `del` is set).
#[inline]
fn run_len(b: &[u8], del: bool) -> usize {
    b.iter()
        .position(|&c| !(plain(c) || (del && c == 0x7f)))
        .unwrap_or(b.len())
}

/// True for a byte that a string run copies unchanged in both the reader and the canonical
/// writer: printable ASCII except `"` and `\`.
#[inline]
fn plain(c: u8) -> bool {
    (0x20..0x7f).contains(&c) && c != b'"' && c != b'\\'
}

impl Parser<'_> {
    fn err(&self, code: Code, msg: &str) -> Error {
        Error::at(
            code,
            render_path(self.b, &self.path),
            format!("{msg} (byte {})", self.i),
        )
    }

    fn ws(&mut self) {
        while self.i < self.b.len() && matches!(self.b[self.i], b' ' | b'\t' | b'\n' | b'\r') {
            self.i += 1;
        }
    }

    fn peek(&self) -> Option<u8> {
        self.b.get(self.i).copied()
    }

    fn value(&mut self, depth: usize) -> Result<Value> {
        match self.peek() {
            None => Err(self.err(Code::InvalidJson, "unexpected end of input")),
            Some(b'{') => self.object(depth + 1),
            Some(b'[') => self.array(depth + 1),
            Some(b'"') => Ok(Value::Str(self.string()?)),
            Some(b't') => self.literal(b"true", Value::Bool(true)),
            Some(b'f') => self.literal(b"false", Value::Bool(false)),
            Some(b'n') => self.literal(b"null", Value::Null),
            Some(b'-' | b'0'..=b'9') => self.number().map(Value::Int),
            Some(c) if c >= 0x80 => {
                Err(self.err(Code::InvalidJson, "non-ASCII byte outside a string"))
            }
            Some(_) => Err(self.err(Code::InvalidJson, "unexpected character")),
        }
    }

    fn literal(&mut self, word: &[u8], v: Value) -> Result<Value> {
        if self.b[self.i..].starts_with(word) {
            self.i += word.len();
            Ok(v)
        } else {
            Err(self.err(Code::InvalidJson, "invalid literal"))
        }
    }

    fn enter(&self, depth: usize) -> Result<()> {
        if depth > self.limits.max_depth {
            Err(self.err(
                Code::NestingTooDeep,
                &format!("nesting deeper than {}", self.limits.max_depth),
            ))
        } else {
            Ok(())
        }
    }

    fn object(&mut self, depth: usize) -> Result<Value> {
        self.enter(depth)?;
        self.i += 1; // '{'
        let mut map = BTreeMap::new();
        self.ws();
        if self.peek() == Some(b'}') {
            self.i += 1;
            return Ok(Value::Object(map));
        }
        loop {
            self.ws();
            if self.peek() != Some(b'"') {
                return Err(self.err(Code::InvalidJson, "expected a string key"));
            }
            let key_at = self.i;
            let key = self.string()?;
            self.ws();
            if self.peek() != Some(b':') {
                return Err(self.err(Code::InvalidJson, "expected ':'"));
            }
            self.i += 1;
            self.ws();
            self.path.push(Seg::Key(key_at));
            if map.contains_key(&key) {
                let e = self.err(Code::DuplicateKey, &format!("duplicate key {key:?}"));
                return Err(e);
            }
            let v = self.value(depth)?;
            self.path.pop();
            map.insert(key, v);
            self.ws();
            match self.peek() {
                Some(b',') => self.i += 1,
                Some(b'}') => {
                    self.i += 1;
                    return Ok(Value::Object(map));
                }
                _ => return Err(self.err(Code::InvalidJson, "expected ',' or '}'")),
            }
        }
    }

    fn array(&mut self, depth: usize) -> Result<Value> {
        self.enter(depth)?;
        self.i += 1; // '['
        let mut items = Vec::new();
        self.ws();
        if self.peek() == Some(b']') {
            self.i += 1;
            return Ok(Value::Array(items));
        }
        loop {
            self.ws();
            self.path.push(Seg::Index(items.len()));
            let v = self.value(depth)?;
            self.path.pop();
            items.push(v);
            self.ws();
            match self.peek() {
                Some(b',') => self.i += 1,
                Some(b']') => {
                    self.i += 1;
                    return Ok(Value::Array(items));
                }
                _ => return Err(self.err(Code::InvalidJson, "expected ',' or ']'")),
            }
        }
    }

    fn hex4(&mut self) -> Result<u32> {
        let mut n = 0u32;
        for _ in 0..4 {
            let c = self
                .peek()
                .ok_or_else(|| self.err(Code::InvalidJson, "truncated \\u escape"))?;
            let d = (c as char)
                .to_digit(16)
                .ok_or_else(|| self.err(Code::InvalidJson, "invalid \\u escape"))?;
            n = n * 16 + d;
            self.i += 1;
        }
        Ok(n)
    }

    fn string(&mut self) -> Result<String> {
        self.i += 1; // opening quote
        let mut s: Vec<u8> = Vec::new();
        loop {
            // Copy a run of plain bytes at once (DEL is plain for the reader too).
            let start = self.i;
            self.i += run_len(&self.b[start..], true);
            s.extend_from_slice(&self.b[start..self.i]);
            let c = self
                .peek()
                .ok_or_else(|| self.err(Code::InvalidJson, "unterminated string"))?;
            match c {
                b'"' => {
                    self.i += 1;
                    // Every byte pushed is ASCII, so this never fails.
                    return String::from_utf8(s)
                        .map_err(|_| self.err(Code::NonAsciiString, "character outside ASCII"));
                }
                b'\\' => s.push(self.escape()?),
                0x00..=0x1f => {
                    return Err(self.err(Code::InvalidJson, "control character in a string"))
                }
                0x80..=0xff => {
                    return Err(self.err(Code::NonAsciiString, "character outside ASCII"))
                }
                _ => {
                    s.push(c);
                    self.i += 1;
                }
            }
        }
    }

    /// Read one escape sequence (the cursor is on the backslash); returns the ASCII byte it means.
    fn escape(&mut self) -> Result<u8> {
        self.i += 1;
        let e = self
            .peek()
            .ok_or_else(|| self.err(Code::InvalidJson, "truncated escape"))?;
        self.i += 1;
        Ok(match e {
            b'"' => b'"',
            b'\\' => b'\\',
            b'/' => b'/',
            b'b' => 0x08,
            b'f' => 0x0c,
            b'n' => b'\n',
            b'r' => b'\r',
            b't' => b'\t',
            b'u' => {
                let n = self.hex4()?;
                if n > 0x7f {
                    return Err(self.err(Code::NonAsciiString, "escaped character outside ASCII"));
                }
                // n <= 0x7f always fits
                u8::try_from(n).unwrap_or(0)
            }
            _ => return Err(self.err(Code::InvalidJson, "invalid escape")),
        })
    }

    fn number(&mut self) -> Result<i64> {
        let start = self.i;
        let neg = self.peek() == Some(b'-');
        if neg {
            self.i += 1;
        }
        let digits_start = self.i;
        match self.peek() {
            Some(b'0') => {
                self.i += 1;
                if matches!(self.peek(), Some(b'0'..=b'9')) {
                    return Err(self.err(Code::InvalidJson, "leading zero"));
                }
            }
            Some(b'1'..=b'9') => {
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.i += 1;
                }
            }
            _ => return Err(self.err(Code::InvalidJson, "expected a digit")),
        }
        let digits_end = self.i;
        if matches!(self.peek(), Some(b'.' | b'e' | b'E')) {
            // Validate the rest of the grammar so a malformed number is not reported as a float.
            if self.peek() == Some(b'.') {
                self.i += 1;
                if !matches!(self.peek(), Some(b'0'..=b'9')) {
                    return Err(self.err(Code::InvalidJson, "expected a digit after '.'"));
                }
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.i += 1;
                }
            }
            if matches!(self.peek(), Some(b'e' | b'E')) {
                self.i += 1;
                if matches!(self.peek(), Some(b'+' | b'-')) {
                    self.i += 1;
                }
                if !matches!(self.peek(), Some(b'0'..=b'9')) {
                    return Err(self.err(Code::InvalidJson, "expected an exponent digit"));
                }
                while matches!(self.peek(), Some(b'0'..=b'9')) {
                    self.i += 1;
                }
            }
            self.i = start;
            return Err(self.err(
                Code::FloatNotAllowed,
                "numbers with a fraction or exponent are outside the wire profile",
            ));
        }
        let digits = &self.b[digits_start..digits_end];
        let mut n: i64 = 0;
        for &d in digits {
            n = match n
                .checked_mul(10)
                .and_then(|x| x.checked_add(i64::from(d - b'0')))
            {
                Some(x) if x <= MAX_SAFE_INTEGER => x,
                _ => {
                    self.i = start;
                    return Err(self.err(
                        Code::UnsafeInteger,
                        "integer magnitude above 9007199254740991",
                    ));
                }
            };
        }
        Ok(if neg { -n } else { n })
    }
}

// ── one-pass canonical form from raw bytes ───────────────────────────────────────────────────────

/// One member of an object being canonicalized: its decoded key (a range of the key arena) and
/// its canonical `"key":value` bytes (a range of the output).
struct Member {
    key: (usize, usize),
    seg: (usize, usize),
}

/// The strict reader and the canonical writer in one pass: no value tree is built. Each object's
/// members are written in input order and reordered in place by key when they arrive unsorted.
/// The checks, their order, the error codes, paths and messages are those of the tree reader
/// (the two are compared by a differential property test).
struct Canon<'a> {
    p: Parser<'a>,
    out: Vec<u8>,
    keys: Vec<u8>,
    members: Vec<Member>,
    scratch: Vec<u8>,
}

/// Above this many keys an object's duplicate check switches from a scan to a set.
const KEY_SCAN_MAX: usize = 64;

fn write_canon_byte(out: &mut Vec<u8>, c: u8) {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    match c {
        b'"' => out.extend_from_slice(b"\\\""),
        b'\\' => out.extend_from_slice(b"\\\\"),
        b'\n' => out.extend_from_slice(b"\\n"),
        b'\r' => out.extend_from_slice(b"\\r"),
        b'\t' => out.extend_from_slice(b"\\t"),
        0x08 => out.extend_from_slice(b"\\b"),
        0x0c => out.extend_from_slice(b"\\f"),
        c if plain(c) => out.push(c),
        c => out.extend_from_slice(&[
            b'\\',
            b'u',
            b'0',
            b'0',
            HEX[usize::from(c >> 4)],
            HEX[usize::from(c & 0x0f)],
        ]),
    }
}

impl Canon<'_> {
    fn value(&mut self, depth: usize) -> Result<()> {
        match self.p.peek() {
            None => Err(self.p.err(Code::InvalidJson, "unexpected end of input")),
            Some(b'{') => self.object(depth + 1),
            Some(b'[') => self.array(depth + 1),
            Some(b'"') => self.string(),
            Some(b't') => self.literal(b"true"),
            Some(b'f') => self.literal(b"false"),
            Some(b'n') => self.literal(b"null"),
            Some(b'-' | b'0'..=b'9') => {
                let n = self.p.number()?;
                let mut buf = [0u8; 20];
                let mut k = buf.len();
                let mut m = n.unsigned_abs();
                loop {
                    k -= 1;
                    buf[k] = b'0' + u8::try_from(m % 10).unwrap_or(0);
                    m /= 10;
                    if m == 0 {
                        break;
                    }
                }
                if n < 0 {
                    self.out.push(b'-');
                }
                self.out.extend_from_slice(&buf[k..]);
                Ok(())
            }
            Some(c) if c >= 0x80 => Err(self
                .p
                .err(Code::InvalidJson, "non-ASCII byte outside a string")),
            Some(_) => Err(self.p.err(Code::InvalidJson, "unexpected character")),
        }
    }

    fn literal(&mut self, word: &[u8]) -> Result<()> {
        if self.p.b[self.p.i..].starts_with(word) {
            self.p.i += word.len();
            self.out.extend_from_slice(word);
            Ok(())
        } else {
            Err(self.p.err(Code::InvalidJson, "invalid literal"))
        }
    }

    /// A string value, written in canonical form as it is read.
    fn string(&mut self) -> Result<()> {
        let p = &mut self.p;
        p.i += 1;
        self.out.push(b'"');
        loop {
            let start = p.i;
            p.i += run_len(&p.b[start..], false);
            self.out.extend_from_slice(&p.b[start..p.i]);
            let c = p
                .peek()
                .ok_or_else(|| p.err(Code::InvalidJson, "unterminated string"))?;
            match c {
                b'"' => {
                    p.i += 1;
                    self.out.push(b'"');
                    return Ok(());
                }
                b'\\' => {
                    let e = p.escape()?;
                    write_canon_byte(&mut self.out, e);
                }
                0x00..=0x1f => {
                    return Err(p.err(Code::InvalidJson, "control character in a string"))
                }
                0x80..=0xff => return Err(p.err(Code::NonAsciiString, "character outside ASCII")),
                c => {
                    // DEL: accepted, written as an escape
                    write_canon_byte(&mut self.out, c);
                    p.i += 1;
                }
            }
        }
    }

    /// A key: decoded into the key arena (the caller writes its canonical form).
    fn key(&mut self) -> Result<()> {
        let p = &mut self.p;
        p.i += 1;
        loop {
            let start = p.i;
            p.i += run_len(&p.b[start..], true);
            self.keys.extend_from_slice(&p.b[start..p.i]);
            let c = p
                .peek()
                .ok_or_else(|| p.err(Code::InvalidJson, "unterminated string"))?;
            match c {
                b'"' => {
                    p.i += 1;
                    return Ok(());
                }
                b'\\' => {
                    let e = p.escape()?;
                    self.keys.push(e);
                }
                0x00..=0x1f => {
                    return Err(p.err(Code::InvalidJson, "control character in a string"))
                }
                _ => return Err(p.err(Code::NonAsciiString, "character outside ASCII")),
            }
        }
    }

    fn object(&mut self, depth: usize) -> Result<()> {
        self.p.enter(depth)?;
        self.p.i += 1; // '{'
        self.out.push(b'{');
        self.p.ws();
        if self.p.peek() == Some(b'}') {
            self.p.i += 1;
            self.out.push(b'}');
            return Ok(());
        }
        let base = self.members.len();
        let key_base = self.keys.len();
        let mut sorted = true;
        let mut set: Option<std::collections::BTreeSet<Vec<u8>>> = None;
        loop {
            self.p.ws();
            if self.p.peek() != Some(b'"') {
                return Err(self.p.err(Code::InvalidJson, "expected a string key"));
            }
            let key_at = self.p.i;
            let ks = self.keys.len();
            self.key()?;
            let ke = self.keys.len();
            self.p.ws();
            if self.p.peek() != Some(b':') {
                return Err(self.p.err(Code::InvalidJson, "expected ':'"));
            }
            self.p.i += 1;
            self.p.ws();
            self.p.path.push(Seg::Key(key_at));
            let count = self.members.len() - base;
            let key = &self.keys[ks..ke];
            let duplicate = if let Some(set) = set.as_mut() {
                !set.insert(key.to_vec())
            } else if count >= KEY_SCAN_MAX {
                let mut all: std::collections::BTreeSet<Vec<u8>> = self.members[base..]
                    .iter()
                    .map(|m| self.keys[m.key.0..m.key.1].to_vec())
                    .collect();
                let dup = !all.insert(key.to_vec());
                set = Some(all);
                dup
            } else {
                self.members[base..]
                    .iter()
                    .any(|m| &self.keys[m.key.0..m.key.1] == key)
            };
            if duplicate {
                let name = String::from_utf8_lossy(key).into_owned();
                return Err(self
                    .p
                    .err(Code::DuplicateKey, &format!("duplicate key {name:?}")));
            }
            if let Some(last) = self.members.last().filter(|_| count > 0) {
                if self.keys[last.key.0..last.key.1] > *key {
                    sorted = false;
                }
                self.out.push(b',');
            }
            let ms = self.out.len();
            self.out.push(b'"');
            let key = &self.keys[ks..ke];
            if key.iter().all(|&c| plain(c)) {
                self.out.extend_from_slice(key);
            } else {
                for &c in key {
                    write_canon_byte(&mut self.out, c);
                }
            }
            self.out.extend_from_slice(b"\":");
            self.value(depth)?;
            self.p.path.pop();
            self.members.push(Member {
                key: (ks, ke),
                seg: (ms, self.out.len()),
            });
            self.p.ws();
            match self.p.peek() {
                Some(b',') => self.p.i += 1,
                Some(b'}') => {
                    self.p.i += 1;
                    if !sorted {
                        self.reorder(base);
                    }
                    self.out.push(b'}');
                    self.members.truncate(base);
                    self.keys.truncate(key_base);
                    return Ok(());
                }
                _ => return Err(self.p.err(Code::InvalidJson, "expected ',' or '}'")),
            }
        }
    }

    /// Rewrite the members of the open object starting at `base` in key order.
    fn reorder(&mut self, base: usize) {
        let region = self.members[base].seg.0;
        self.scratch.clear();
        self.scratch.extend_from_slice(&self.out[region..]);
        let keys = &self.keys;
        let mut order: Vec<&Member> = self.members[base..].iter().collect();
        order.sort_by(|a, b| keys[a.key.0..a.key.1].cmp(&keys[b.key.0..b.key.1]));
        self.out.truncate(region);
        for (j, m) in order.iter().enumerate() {
            if j > 0 {
                self.out.push(b',');
            }
            self.out
                .extend_from_slice(&self.scratch[m.seg.0 - region..m.seg.1 - region]);
        }
    }

    fn array(&mut self, depth: usize) -> Result<()> {
        self.p.enter(depth)?;
        self.p.i += 1; // '['
        self.out.push(b'[');
        self.p.ws();
        if self.p.peek() == Some(b']') {
            self.p.i += 1;
            self.out.push(b']');
            return Ok(());
        }
        let mut n = 0usize;
        loop {
            self.p.ws();
            if n > 0 {
                self.out.push(b',');
            }
            self.p.path.push(Seg::Index(n));
            self.value(depth)?;
            self.p.path.pop();
            n += 1;
            self.p.ws();
            match self.p.peek() {
                Some(b',') => self.p.i += 1,
                Some(b']') => {
                    self.p.i += 1;
                    self.out.push(b']');
                    return Ok(());
                }
                _ => return Err(self.p.err(Code::InvalidJson, "expected ',' or ']'")),
            }
        }
    }
}

/// Read `text` strictly under `limits` and append its canonical bytes to `out`, in one pass
/// without building a value tree. Accepts and rejects exactly what [`parse_with`] does, with the
/// same codes, paths and messages, and writes what [`to_string`] writes for the parsed value.
/// `out` is cleared first.
pub fn canonicalize_into(text: &[u8], limits: Limits, out: &mut Vec<u8>) -> Result<()> {
    if text.len() > limits.max_bytes {
        return Err(too_large(text.len() as u64, limits));
    }
    if let Err(e) = std::str::from_utf8(text) {
        return Err(Error::at(
            Code::InvalidJson,
            "$",
            format!("document is not UTF-8 (byte {})", e.valid_up_to()),
        ));
    }
    out.clear();
    let mut c = Canon {
        p: Parser {
            b: text,
            i: 0,
            limits,
            path: Vec::with_capacity(8),
        },
        out: std::mem::take(out),
        keys: Vec::with_capacity(256),
        members: Vec::with_capacity(32),
        scratch: Vec::new(),
    };
    c.out.reserve(text.len());
    c.p.ws();
    let r = c.value(0).and_then(|()| {
        c.p.ws();
        if c.p.i == c.p.b.len() {
            Ok(())
        } else {
            Err(c
                .p
                .err(Code::InvalidJson, "unexpected data after the document"))
        }
    });
    *out = c.out;
    r
}

/// Canonical bytes of JSON text, read strictly in one pass (see [`canonicalize_into`]).
pub fn canonicalize(text: &[u8], limits: Limits) -> Result<Vec<u8>> {
    let mut out = Vec::with_capacity(text.len());
    canonicalize_into(text, limits, &mut out)?;
    Ok(out)
}

/// SHA-256 of the canonical bytes of JSON text, read strictly in one pass.
pub fn digest_text(text: &[u8], limits: Limits) -> Result<String> {
    canonicalize(text, limits).map(|c| sha256_hex(&c))
}

/// Check that a programmatically built value stays inside the profile.
pub fn check_profile(v: &Value) -> Result<()> {
    fn walk(v: &Value, path: &mut String) -> Result<()> {
        match v {
            Value::Null | Value::Bool(_) => Ok(()),
            Value::Int(n) => {
                if n.unsigned_abs() > MAX_SAFE_INTEGER.unsigned_abs() {
                    Err(Error::at(
                        Code::UnsafeInteger,
                        path.clone(),
                        "unsafe integer",
                    ))
                } else {
                    Ok(())
                }
            }
            Value::Str(s) => {
                if s.is_ascii() {
                    Ok(())
                } else {
                    Err(Error::at(
                        Code::NonAsciiString,
                        path.clone(),
                        "string outside ASCII",
                    ))
                }
            }
            Value::Array(items) => {
                for (i, item) in items.iter().enumerate() {
                    let len = path.len();
                    let _ = write!(path, "[{i}]");
                    walk(item, path)?;
                    path.truncate(len);
                }
                Ok(())
            }
            Value::Object(m) => {
                for (k, item) in m {
                    let len = path.len();
                    path.push('.');
                    path.push_str(k);
                    if !k.is_ascii() {
                        return Err(Error::at(
                            Code::NonAsciiString,
                            path.clone(),
                            "key outside ASCII",
                        ));
                    }
                    walk(item, path)?;
                    path.truncate(len);
                }
                Ok(())
            }
        }
    }
    walk(v, &mut String::from("$"))
}

fn write_str(out: &mut String, s: &str) {
    out.push('"');
    let b = s.as_bytes();
    let mut i = 0;
    while i < b.len() {
        // Copy a run of bytes the canonical form keeps unchanged.
        let start = i;
        while i < b.len() && plain(b[i]) {
            i += 1;
        }
        out.push_str(&s[start..i]);
        let Some(ch) = s[i..].chars().next() else {
            break;
        };
        i += ch.len_utf8();
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            _ => {
                // Control characters, DEL and (outside canonical use) non-ASCII as \u escapes,
                // UTF-16 surrogate pairs above the BMP.
                let mut buf = [0u16; 2];
                for unit in ch.encode_utf16(&mut buf) {
                    let _ = write!(out, "\\u{unit:04x}");
                }
            }
        }
    }
    out.push('"');
}

fn write_value(out: &mut String, v: &Value) {
    match v {
        Value::Null => out.push_str("null"),
        Value::Bool(true) => out.push_str("true"),
        Value::Bool(false) => out.push_str("false"),
        Value::Int(n) => {
            let _ = write!(out, "{n}");
        }
        Value::Str(s) => write_str(out, s),
        Value::Array(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_value(out, item);
            }
            out.push(']');
        }
        Value::Object(m) => {
            out.push('{');
            for (i, (k, item)) in m.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_str(out, k);
                out.push(':');
                write_value(out, item);
            }
            out.push('}');
        }
    }
}

/// Serialize compactly with sorted keys, without the profile check (used for output documents).
pub fn to_string(v: &Value) -> String {
    let mut out = String::new();
    write_value(&mut out, v);
    out
}

/// The canonical text of a profile value.
pub fn canonical_string(v: &Value) -> Result<String> {
    check_profile(v)?;
    Ok(to_string(v))
}

/// The canonical bytes of a profile value.
pub fn canonical_bytes(v: &Value) -> Result<Vec<u8>> {
    canonical_string(v).map(String::into_bytes)
}

/// The `input_too_large` error for a document of `len` bytes under `limits`.
pub(crate) fn too_large(len: u64, limits: Limits) -> Error {
    Error::at(
        Code::InputTooLarge,
        "$",
        format!("document is {len} bytes; the bound is {}", limits.max_bytes),
    )
}

/// Lowercase hex SHA-256 of `bytes`.
pub fn sha256_hex(bytes: &[u8]) -> String {
    hex(&Sha256::digest(bytes))
}

/// Lowercase hex of a finished digest.
pub(crate) fn hex(digest: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut s = String::with_capacity(2 * digest.len());
    for b in digest {
        s.push(char::from(HEX[usize::from(b >> 4)]));
        s.push(char::from(HEX[usize::from(b & 0x0f)]));
    }
    s
}

/// The content digest: SHA-256 of the canonical bytes.
pub fn content_digest(v: &Value) -> Result<String> {
    canonical_bytes(v).map(|b| sha256_hex(&b))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn code(text: &str) -> Code {
        parse(text).unwrap_err().code
    }

    #[test]
    fn rejections_carry_stable_codes() {
        assert_eq!(code(r#"{"a":1,"a":1}"#), Code::DuplicateKey);
        assert_eq!(code(r#"{"a":1.0}"#), Code::FloatNotAllowed);
        assert_eq!(code(r#"{"a":1e3}"#), Code::FloatNotAllowed);
        assert_eq!(code("{\"a\":\"\u{e9}\"}"), Code::NonAsciiString);
        assert_eq!(code(r#"{"a":"é"}"#), Code::NonAsciiString);
        assert_eq!(code(r#"{"é":1}"#), Code::NonAsciiString);
        assert_eq!(code(r#"{"a":9007199254740992}"#), Code::UnsafeInteger);
        assert_eq!(code(r#"{"a":-9007199254740992}"#), Code::UnsafeInteger);
        assert_eq!(code(r#"{"a":NaN}"#), Code::InvalidJson);
        assert_eq!(code(r#"{"a":01}"#), Code::InvalidJson);
        assert_eq!(code(r#"{"a":1} x"#), Code::InvalidJson);
        assert_eq!(code("\"a\nb\""), Code::InvalidJson);
        assert_eq!(code(&"[".repeat(40)), Code::NestingTooDeep);
        let big = format!("\"{}\"", "a".repeat(Limits::RECORD.max_bytes));
        assert_eq!(code(&big), Code::InputTooLarge);
    }

    #[test]
    fn safe_integer_boundaries_are_inclusive() {
        assert_eq!(
            parse("9007199254740991").unwrap(),
            Value::Int(MAX_SAFE_INTEGER)
        );
        assert_eq!(
            parse("-9007199254740991").unwrap(),
            Value::Int(-MAX_SAFE_INTEGER)
        );
        assert_eq!(parse("-0").unwrap(), Value::Int(0));
    }

    #[test]
    fn error_paths_locate_the_value() {
        let e = parse(r#"{"rules":[{"limit":1.5}]}"#).unwrap_err();
        assert_eq!(e.issues[0].path, "$.rules[0].limit");
        let e = parse(r#"{"a":{"b":1,"b":2}}"#).unwrap_err();
        assert_eq!(e.issues[0].path, "$.a.b");
    }

    #[test]
    fn canonical_form_matches_the_reference_escaping() {
        let v = parse(r#"{"b":[1,true,null],"a":"q\"\\\n\u0001\u007f/"}"#).unwrap();
        assert_eq!(
            canonical_string(&v).unwrap(),
            r#"{"a":"q\"\\\n\u0001\u007f/","b":[1,true,null]}"#
        );
    }
}

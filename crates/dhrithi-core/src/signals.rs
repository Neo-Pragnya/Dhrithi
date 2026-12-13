//! Helpers shared by the Stage B signal modules ([`crate::obs`], [`crate::slo`], [`crate::bind`],
//! [`crate::regress`]): exact rationals, exact decimal strings, wire-time arithmetic and a closed-object
//! reader that collects every issue before failing.
//!
//! Nothing here reads a clock or produces a float. Every quantity is an integer or a ratio of
//! integers; a ratio keeps its numerator and denominator as computed so a consumer can see the
//! evidence behind a fraction, plus its reduced form and, when it terminates, an exact decimal string.

use crate::error::{Code, Error, Issue, Result};
use crate::json::{obj, Value, MAX_SAFE_INTEGER};
use crate::wire::{check_major, is_digest, is_identifier, valid_wire_time};
use std::collections::BTreeMap;

// ── exact arithmetic ─────────────────────────────────────────────────────────────────────────────

/// Greatest common divisor (binary algorithm: no 128-bit division).
pub fn gcd(mut a: u128, mut b: u128) -> u128 {
    if a == 0 {
        return b;
    }
    if b == 0 {
        return a;
    }
    if (a | b) >> 64 == 0 {
        return u128::from(gcd64(a as u64, b as u64));
    }
    let shift = (a | b).trailing_zeros();
    a >>= a.trailing_zeros();
    loop {
        b >>= b.trailing_zeros();
        if a > b {
            std::mem::swap(&mut a, &mut b);
        }
        b -= a;
        if b == 0 {
            return a << shift;
        }
    }
}

fn gcd64(mut a: u64, mut b: u64) -> u64 {
    let shift = (a | b).trailing_zeros();
    a >>= a.trailing_zeros();
    loop {
        b >>= b.trailing_zeros();
        if a > b {
            std::mem::swap(&mut a, &mut b);
        }
        b -= a;
        if b == 0 {
            return a << shift;
        }
    }
}

/// A non-negative exact ratio. `numerator` and `denominator` are kept as computed (not reduced),
/// so a fraction such as 2/100 still shows the denominator 100 it was measured over.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Ratio {
    /// Numerator as computed.
    pub numerator: u128,
    /// Denominator as computed (never zero).
    pub denominator: u128,
}

impl Ratio {
    /// A ratio; `None` when the denominator is zero (an undefined value is never coerced to zero).
    pub fn new(numerator: u128, denominator: u128) -> Option<Ratio> {
        (denominator != 0).then_some(Ratio {
            numerator,
            denominator,
        })
    }

    /// The reduced pair.
    pub fn reduced(self) -> (u128, u128) {
        let g = gcd(self.numerator, self.denominator).max(1);
        (self.numerator / g, self.denominator / g)
    }

    /// `a/b ÷ c/d` = `ad / bc`, reduced; `None` when the divisor is zero or the product overflows.
    pub fn checked_div(self, other: Ratio) -> Option<Ratio> {
        let (a, b) = self.reduced();
        let (c, d) = other.reduced();
        if c == 0 {
            return None;
        }
        let g1 = gcd(a, c).max(1);
        let g2 = gcd(d, b).max(1);
        let n = (a / g1).checked_mul(d / g2)?;
        let m = (b / g2).checked_mul(c / g1)?;
        Ratio::new(n, m)
    }

    /// Exact comparison `self >= other`.
    pub fn ge(self, other: Ratio) -> bool {
        let (a, b) = self.reduced();
        let (c, d) = other.reduced();
        // a/b >= c/d  ⇔  a*d >= c*b (all positive denominators); fall back to a widening compare.
        match (a.checked_mul(d), c.checked_mul(b)) {
            (Some(l), Some(r)) => l >= r,
            _ => wide_ge(a, d, c, b),
        }
    }

    /// The reduced text: `"1/50"`, or `"6"` for an integer.
    pub fn reduced_text(self) -> String {
        let (n, d) = self.reduced();
        if d == 1 {
            n.to_string()
        } else {
            format!("{n}/{d}")
        }
    }

    /// The exact terminating decimal (`"0.02"`), or `None` when the reduced denominator has a
    /// prime factor other than 2 and 5 (or the scaled value would overflow).
    pub fn decimal(self) -> Option<String> {
        let (n, d) = self.reduced();
        let (mut rest, mut twos, mut fives) = (d, 0u32, 0u32);
        while rest % 2 == 0 {
            rest /= 2;
            twos += 1;
        }
        while rest % 5 == 0 {
            rest /= 5;
            fives += 1;
        }
        if rest != 1 {
            return None;
        }
        let k = twos.max(fives);
        let scale = 2u128
            .checked_pow(k - twos)?
            .checked_mul(5u128.checked_pow(k - fives)?)?;
        let scaled = n.checked_mul(scale)?;
        if k == 0 {
            return Some(scaled.to_string());
        }
        let digits = format!("{scaled:0>width$}", width = k as usize + 1);
        let (int, frac) = digits.split_at(digits.len() - k as usize);
        Some(format!("{int}.{frac}"))
    }

    /// JSON form: `{"numerator", "denominator", "reduced", "decimal"}`. An integer beyond the safe
    /// range is written as `null`; the `reduced` text always carries the exact value.
    pub fn to_value(self) -> Value {
        obj([
            ("numerator", safe_int(self.numerator)),
            ("denominator", safe_int(self.denominator)),
            ("reduced", self.reduced_text().into()),
            ("decimal", self.decimal().into()),
        ])
    }

    /// JSON form of an optional ratio (`null` for an undefined value).
    pub fn opt_value(r: Option<Ratio>) -> Value {
        r.map_or(Value::Null, Ratio::to_value)
    }
}

/// a*d >= c*b without overflow, via 256-bit schoolbook multiplication.
fn wide_ge(a: u128, d: u128, c: u128, b: u128) -> bool {
    mul_wide(a, d) >= mul_wide(c, b)
}

fn mul_wide(x: u128, y: u128) -> (u128, u128) {
    let mask = u128::from(u64::MAX);
    let (x0, x1) = (x & mask, x >> 64);
    let (y0, y1) = (y & mask, y >> 64);
    let p00 = x0 * y0;
    let p01 = x0 * y1;
    let p10 = x1 * y0;
    let p11 = x1 * y1;
    let mid = (p00 >> 64) + (p01 & mask) + (p10 & mask);
    let lo = (p00 & mask) | (mid << 64);
    let hi = p11 + (p01 >> 64) + (p10 >> 64) + (mid >> 64);
    (hi, lo)
}

/// A safe JSON integer, or `null` beyond the profile's range.
pub fn safe_int(n: u128) -> Value {
    i64::try_from(n)
        .ok()
        .filter(|v| *v <= MAX_SAFE_INTEGER)
        .map_or(Value::Null, Value::Int)
}

/// Parse an exact non-negative decimal string (`"0.999"`, `"14.4"`, `"6"`): at most 18 integer
/// and 18 fractional digits. Returns the ratio `digits / 10^fraction_len`.
pub fn parse_decimal(s: &str) -> Option<Ratio> {
    let (int, frac) = match s.split_once('.') {
        Some((i, f)) => (i, Some(f)),
        None => (s, None),
    };
    let ok = |p: &str| !p.is_empty() && p.len() <= 18 && p.bytes().all(|c| c.is_ascii_digit());
    if !ok(int) || frac.is_some_and(|f| !ok(f)) {
        return None;
    }
    let frac = frac.unwrap_or("");
    let digits: u128 = format!("{int}{frac}").parse().ok()?;
    let den = 10u128.checked_pow(u32::try_from(frac.len()).ok()?)?;
    Ratio::new(digits, den)
}

// ── time ─────────────────────────────────────────────────────────────────────────────────────────

fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let mp = (m + 9) % 12;
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

/// Seconds since 1970-01-01T00:00:00Z of a valid wire time, or `None` for any other string.
pub fn epoch_seconds(s: &str) -> Option<i64> {
    if !valid_wire_time(s) {
        return None;
    }
    let n = |a: usize, b: usize| s[a..b].parse::<i64>().ok();
    let days = days_from_civil(n(0, 4)?, n(5, 7)?, n(8, 10)?);
    Some(days * 86_400 + n(11, 13)? * 3_600 + n(14, 16)? * 60 + n(17, 19)?)
}

// ── closed-object reader ─────────────────────────────────────────────────────────────────────────

/// Reads one closed JSON object, collecting every issue. Absent and `null` are distinguished:
/// `opt_*` readers return `None` for an absent key; `null` is a type error unless the field
/// explicitly allows it (see [`Obj::nullable`]).
pub struct Obj<'a> {
    map: &'a BTreeMap<String, Value>,
    path: String,
}

/// An empty object used when the value is not an object (all lookups then report nothing extra).
static EMPTY: BTreeMap<String, Value> = BTreeMap::new();

impl<'a> Obj<'a> {
    /// Open `v` at `path`, rejecting keys outside `allowed`. A non-object pushes `not_an_object`.
    pub fn open(v: &'a Value, path: &str, allowed: &[&str], is: &mut Vec<Issue>) -> Obj<'a> {
        let map = match v.as_object() {
            Some(m) => {
                for key in m.keys() {
                    if !allowed.contains(&key.as_str()) {
                        is.push(Issue::new(
                            Code::UnknownField,
                            format!("{path}.{key}"),
                            format!("field {key:?} is not part of the closed schema"),
                        ));
                    }
                }
                m
            }
            None => {
                is.push(Issue::new(
                    Code::NotAnObject,
                    path,
                    format!("expected an object, found {}", v.type_name()),
                ));
                &EMPTY
            }
        };
        Obj {
            map,
            path: path.to_owned(),
        }
    }

    /// The path of a field.
    pub fn at(&self, key: &str) -> String {
        format!("{}.{key}", self.path)
    }

    /// The path of an array item.
    pub fn item(&self, key: &str, i: usize) -> String {
        format!("{}.{key}[{i}]", self.path)
    }

    /// The raw value of a field, if present.
    pub fn get(&self, key: &str) -> Option<&'a Value> {
        self.map.get(key)
    }

    /// True when the key is present (even as `null`).
    pub fn has(&self, key: &str) -> bool {
        self.map.contains_key(key)
    }

    /// A required field (pushes `missing_field`).
    pub fn req(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a Value> {
        let v = self.map.get(key);
        if v.is_none() {
            is.push(Issue::new(
                Code::MissingField,
                self.at(key),
                format!("required field {key:?} is missing"),
            ));
        }
        v
    }

    fn type_err(&self, key: &str, want: &str, v: &Value, is: &mut Vec<Issue>) {
        is.push(Issue::new(
            Code::InvalidType,
            self.at(key),
            format!("expected {want}, found {}", v.type_name()),
        ));
    }

    fn as_str(&self, key: &str, v: &'a Value, is: &mut Vec<Issue>) -> Option<&'a str> {
        let s = v.as_str();
        if s.is_none() {
            self.type_err(key, "a string", v, is);
        }
        s
    }

    /// A required string.
    pub fn str(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a str> {
        let v = self.req(key, is)?;
        self.as_str(key, v, is)
    }

    /// An optional string (absent → `None`).
    pub fn opt_str(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a str> {
        let v = self.get(key)?;
        self.as_str(key, v, is)
    }

    fn check_ident(&self, key: &str, s: &'a str, is: &mut Vec<Issue>) -> Option<&'a str> {
        if is_identifier(s) {
            Some(s)
        } else {
            is.push(Issue::new(
                Code::InvalidIdentifier,
                self.at(key),
                "identifier must match ^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$",
            ));
            None
        }
    }

    /// A required identifier.
    pub fn ident(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a str> {
        let s = self.str(key, is)?;
        self.check_ident(key, s, is)
    }

    /// An optional identifier.
    pub fn opt_ident(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a str> {
        let s = self.opt_str(key, is)?;
        self.check_ident(key, s, is)
    }

    /// A required SHA-256 digest.
    pub fn digest(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a str> {
        let s = self.str(key, is)?;
        if is_digest(s) {
            Some(s)
        } else {
            is.push(Issue::new(
                Code::InvalidDigest,
                self.at(key),
                "digest must be 64 lowercase hexadecimal characters",
            ));
            None
        }
    }

    fn check_uint(&self, key: &str, v: &Value, is: &mut Vec<Issue>) -> Option<u64> {
        match v.as_int() {
            Some(n) if n >= 0 => u64::try_from(n).ok(),
            Some(n) => {
                is.push(Issue::new(
                    Code::OutOfRange,
                    self.at(key),
                    format!("{n} is negative; expected 0 or more"),
                ));
                None
            }
            None => {
                self.type_err(key, "an integer", v, is);
                None
            }
        }
    }

    /// A required non-negative integer.
    pub fn uint(&self, key: &str, is: &mut Vec<Issue>) -> Option<u64> {
        let v = self.req(key, is)?;
        self.check_uint(key, v, is)
    }

    /// A required integer of at least 1.
    pub fn positive(&self, key: &str, is: &mut Vec<Issue>) -> Option<u64> {
        let n = self.uint(key, is)?;
        if n == 0 {
            is.push(Issue::new(
                Code::OutOfRange,
                self.at(key),
                "expected an integer of at least 1",
            ));
            return None;
        }
        Some(n)
    }

    /// An optional non-negative integer.
    pub fn opt_uint(&self, key: &str, is: &mut Vec<Issue>) -> Option<u64> {
        let v = self.get(key)?;
        self.check_uint(key, v, is)
    }

    /// A field that may be absent or `null` (→ `None`) or a value passed to `read`.
    pub fn nullable<T>(
        &self,
        key: &str,
        is: &mut Vec<Issue>,
        read: impl FnOnce(&'a Value, &mut Vec<Issue>) -> Option<T>,
    ) -> Option<T> {
        match self.get(key) {
            None | Some(Value::Null) => None,
            Some(v) => read(v, is),
        }
    }

    /// A required boolean.
    pub fn bool(&self, key: &str, is: &mut Vec<Issue>) -> Option<bool> {
        let v = self.req(key, is)?;
        match v {
            Value::Bool(b) => Some(*b),
            other => {
                self.type_err(key, "a boolean", other, is);
                None
            }
        }
    }

    /// An optional boolean.
    pub fn opt_bool(&self, key: &str, is: &mut Vec<Issue>) -> Option<bool> {
        match self.get(key)? {
            Value::Bool(b) => Some(*b),
            other => {
                self.type_err(key, "a boolean", other, is);
                None
            }
        }
    }

    /// A required wire time, as epoch seconds.
    pub fn time(&self, key: &str, is: &mut Vec<Issue>) -> Option<i64> {
        let s = self.str(key, is)?;
        let t = epoch_seconds(s);
        if t.is_none() {
            is.push(Issue::new(
                Code::InvalidTime,
                self.at(key),
                "time must be a calendar-valid UTC instant YYYY-MM-DDTHH:MM:SSZ",
            ));
        }
        t
    }

    /// A required string from a fixed set.
    pub fn one_of(
        &self,
        key: &str,
        allowed: &[&'static str],
        is: &mut Vec<Issue>,
    ) -> Option<&'static str> {
        let s = self.str(key, is)?;
        let found = allowed.iter().find(|a| **a == s).copied();
        if found.is_none() {
            is.push(Issue::new(
                Code::InvalidValue,
                self.at(key),
                format!("{s:?} is not one of {allowed:?}"),
            ));
        }
        found
    }

    /// A required exact decimal string.
    pub fn decimal(&self, key: &str, is: &mut Vec<Issue>) -> Option<Ratio> {
        let s = self.str(key, is)?;
        let r = parse_decimal(s);
        if r.is_none() {
            is.push(Issue::new(
                Code::InvalidValue,
                self.at(key),
                "expected an exact non-negative decimal string such as \"0.999\"",
            ));
        }
        r
    }

    /// A required array (may be empty).
    pub fn array(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a [Value]> {
        let v = self.req(key, is)?;
        let a = v.as_array();
        if a.is_none() {
            self.type_err(key, "an array", v, is);
        }
        a
    }

    /// A required non-empty array.
    pub fn nonempty(&self, key: &str, is: &mut Vec<Issue>) -> Option<&'a [Value]> {
        let a = self.array(key, is)?;
        if a.is_empty() {
            is.push(Issue::new(
                Code::EmptyArray,
                self.at(key),
                "at least one item is required",
            ));
            return None;
        }
        Some(a)
    }

    /// A required array of identifiers (duplicates rejected with `duplicate_rule_id`).
    pub fn idents(&self, key: &str, is: &mut Vec<Issue>) -> Option<Vec<&'a str>> {
        let items = self.array(key, is)?;
        Some(self.ident_items(key, items, is))
    }

    /// An optional array of identifiers.
    pub fn opt_idents(&self, key: &str, is: &mut Vec<Issue>) -> Option<Vec<&'a str>> {
        let v = self.get(key)?;
        match v.as_array() {
            Some(items) => Some(self.ident_items(key, items, is)),
            None => {
                self.type_err(key, "an array", v, is);
                None
            }
        }
    }

    fn ident_items(&self, key: &str, items: &'a [Value], is: &mut Vec<Issue>) -> Vec<&'a str> {
        let mut out: Vec<&'a str> = Vec::with_capacity(items.len());
        for (i, item) in items.iter().enumerate() {
            match item.as_str() {
                Some(s) if is_identifier(s) => {
                    if out.contains(&s) {
                        is.push(Issue::new(
                            Code::DuplicateRuleId,
                            self.item(key, i),
                            format!("{s:?} is listed twice"),
                        ));
                    } else {
                        out.push(s);
                    }
                }
                Some(_) => is.push(Issue::new(
                    Code::InvalidIdentifier,
                    self.item(key, i),
                    "identifier must match ^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$",
                )),
                None => is.push(Issue::new(
                    Code::InvalidType,
                    self.item(key, i),
                    format!("expected a string, found {}", item.type_name()),
                )),
            }
        }
        out
    }
}

/// Check the record's `schema` before anything else: an unsupported major is an
/// `unsupported_version` error that names the expected schema.
pub fn require_schema(v: &Value, expected: &str) -> Result<()> {
    match check_major(v, expected, "$") {
        None => Ok(()),
        Some(issue) => Err(Error::from_issues(
            format!("expected schema {expected:?}"),
            vec![issue],
        )),
    }
}

/// Fail with every collected issue, or succeed when there are none.
pub fn finish(summary: &str, is: Vec<Issue>) -> Result<()> {
    if is.is_empty() {
        Ok(())
    } else {
        Err(Error::from_issues(summary, is))
    }
}

/// A result-level reason (not an error): a stable code plus optional detail fields.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Reason {
    /// Stable reason code.
    pub code: &'static str,
    /// Extra fields, sorted by key.
    pub detail: BTreeMap<String, Value>,
}

impl Reason {
    /// A reason with no detail.
    pub fn new(code: &'static str) -> Reason {
        Reason {
            code,
            detail: BTreeMap::new(),
        }
    }

    /// Add a detail field.
    #[must_use]
    pub fn with(mut self, key: &str, value: impl Into<Value>) -> Reason {
        self.detail.insert(key.to_owned(), value.into());
        self
    }

    /// JSON form: `{"code", ...detail}`.
    pub fn to_value(&self) -> Value {
        let mut m = self.detail.clone();
        m.insert("code".into(), self.code.into());
        Value::Object(m)
    }
}

/// JSON array of reasons.
pub fn reasons_value(rs: &[Reason]) -> Value {
    Value::Array(rs.iter().map(Reason::to_value).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ratio_keeps_the_measured_denominator_and_reduces_on_request() {
        let r = Ratio::new(2, 100).unwrap();
        assert_eq!((r.numerator, r.denominator), (2, 100));
        assert_eq!(r.reduced_text(), "1/50");
        assert_eq!(r.decimal().as_deref(), Some("0.02"));
        assert_eq!(Ratio::new(1, 3).unwrap().decimal(), None);
        assert_eq!(Ratio::new(6, 1).unwrap().decimal().as_deref(), Some("6"));
        assert_eq!(Ratio::new(0, 7).unwrap().decimal().as_deref(), Some("0"));
        assert!(Ratio::new(1, 0).is_none());
    }

    #[test]
    fn binary_gcd_matches_euclid() {
        fn euclid(mut a: u128, mut b: u128) -> u128 {
            while b != 0 {
                (a, b) = (b, a % b);
            }
            a
        }
        let samples = [
            0u128,
            1,
            2,
            3,
            6,
            12,
            1000,
            999,
            1 << 70,
            (1 << 70) * 3,
            u128::from(u64::MAX),
            u128::MAX,
        ];
        for &a in &samples {
            for &b in &samples {
                assert_eq!(gcd(a, b), euclid(a, b), "{a} {b}");
            }
        }
    }

    #[test]
    fn decimal_strings_parse_exactly() {
        let r = parse_decimal("0.999").unwrap();
        assert_eq!((r.numerator, r.denominator), (999, 1000));
        assert_eq!(parse_decimal("14.4").unwrap().reduced_text(), "72/5");
        for bad in ["", ".5", "1.", "1e3", "-1", "0x1", "1.2.3"] {
            assert!(parse_decimal(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn exact_division_and_comparison() {
        let bad = Ratio::new(6, 1000).unwrap();
        let allowed = Ratio::new(1, 1000).unwrap();
        let burn = bad.checked_div(allowed).unwrap();
        assert_eq!(burn.reduced(), (6, 1));
        assert!(burn.ge(Ratio::new(6, 1).unwrap()));
        assert!(!burn.ge(Ratio::new(61, 10).unwrap()));
        assert!(bad.checked_div(Ratio::new(0, 1).unwrap()).is_none());
        assert!(wide_ge(u128::MAX, 2, u128::MAX, 1));
        assert!(!wide_ge(u128::MAX, 1, u128::MAX, 2));
    }

    #[test]
    fn epoch_seconds_matches_known_instants() {
        assert_eq!(epoch_seconds("1970-01-01T00:00:00Z"), Some(0));
        assert_eq!(epoch_seconds("2026-01-01T00:00:00Z"), Some(1_767_225_600));
        assert_eq!(epoch_seconds("2024-02-29T12:00:01Z"), Some(1_709_208_001));
        assert_eq!(epoch_seconds("2026-02-30T00:00:00Z"), None);
        assert_eq!(epoch_seconds("2026-01-01T00:00:00+00:00"), None);
    }
}

//! CPython reads `{x:=^9}` in an f-string as `x` with the format spec `=^9`: only parentheses make a
//! walrus there. tree-sitter reads `:=` as the walrus after a name and reports an error for most specs,
//! often for the whole string, so that the file got no findings. The text is therefore scanned before it
//! is parsed, and such an `=` is parsed as `_`: the same length, so every position still fits the
//! original text, which the rules go on reading.
use std::borrow::Cow;

/// Fields and strings nested deeper than this are left as they are: CPython accepts about 150, and each
/// level is a few stack frames.
const MAX_NESTING: usize = 200;

/// `text` as tree-sitter has to see it.
pub(crate) fn plain_format_specs(text: &str) -> Cow<'_, str> {
    if !text.contains(":=") {
        return Cow::Borrowed(text);
    }
    let mut equals = Vec::new();
    code(text.as_bytes(), 0, false, 0, &mut equals);
    if equals.is_empty() {
        return Cow::Borrowed(text);
    }
    let mut bytes = text.as_bytes().to_vec();
    for at in equals {
        bytes[at] = b'_';
    }
    String::from_utf8(bytes).map_or(Cow::Borrowed(text), Cow::Owned)
}

/// Reads code from `i`: the whole file, or the expression of a replacement field (`in_field`), which
/// ends at the `}` or `:` that no bracket encloses. The index of that character, or the end.
fn code(b: &[u8], mut i: usize, in_field: bool, nesting: usize, equals: &mut Vec<usize>) -> usize {
    let mut depth = 0usize;
    while i < b.len() {
        match b[i] {
            b'#' => {
                while i < b.len() && b[i] != b'\n' {
                    i += 1;
                }
                continue;
            }
            b'"' | b'\'' => {
                i = string(b, i, is_formatted(&b[..i]), nesting, equals);
                continue;
            }
            b'(' | b'[' | b'{' => depth += 1,
            b'}' if in_field && depth == 0 => return i,
            b')' | b']' | b'}' => depth = depth.saturating_sub(1),
            b':' if in_field && depth == 0 => {
                if b.get(i + 1) == Some(&b'=') {
                    equals.push(i + 1);
                }
                return i;
            }
            _ => {}
        }
        i += 1;
    }
    i
}

/// Whether the string that opens after `before` has a prefix with `f` (or `t`).
fn is_formatted(before: &[u8]) -> bool {
    let start = before.iter().rposition(|c| !(c.is_ascii_alphanumeric() || *c == b'_')).map_or(0, |at| at + 1);
    let prefix = &before[start..];
    prefix.len() <= 2 && prefix.iter().any(|c| b"fFtT".contains(c)) && prefix.iter().all(|c| b"rRfFtT".contains(c))
}

/// The index after the `\` at `i` and what it escapes. A brace after it still opens or closes a field,
/// and a CR LF line end is escaped as a whole.
fn escape(b: &[u8], i: usize, formatted: bool) -> usize {
    match b.get(i + 1) {
        Some(b'{' | b'}') if formatted => i + 1,
        Some(b'\r') if b.get(i + 2) == Some(&b'\n') => i + 3,
        _ => i + 2,
    }
}

/// The index after the string whose opening quote is at `i`.
fn string(b: &[u8], mut i: usize, formatted: bool, nesting: usize, equals: &mut Vec<usize>) -> usize {
    let quote = b[i];
    let triple = b[i..].starts_with(&[quote; 3]);
    let width = if triple { 3 } else { 1 };
    i += width;
    while i < b.len() {
        match b[i] {
            b'\\' => i = escape(b, i, formatted),
            c if c == quote && (!triple || b[i..].starts_with(&[quote; 3])) => return i + width,
            b'\n' if !triple => return i,
            b'{' if formatted && b.get(i + 1) == Some(&b'{') => i += 2,
            b'{' if formatted => i = field(b, i + 1, quote, nesting + 1, equals),
            _ => i += 1,
        }
    }
    b.len()
}

/// The index after the replacement field that starts at `i`, just inside its `{`.
fn field(b: &[u8], i: usize, quote: u8, nesting: usize, equals: &mut Vec<usize>) -> usize {
    if nesting > MAX_NESTING {
        return b.len();
    }
    let mut i = code(b, i, true, nesting, equals);
    // The `}`, or the format spec, which may hold fields of its own.
    while i < b.len() {
        match b[i] {
            b'}' => return i + 1,
            b'{' => i = field(b, i + 1, quote, nesting + 1, equals),
            b'\\' => i = escape(b, i, true),
            c if c == quote => return i, // not closed: the string ends here
            _ => i += 1,
        }
    }
    i
}

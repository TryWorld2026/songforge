//! This fork serves no web page: the CLI is the only interface.
//!
//! Upstream compiles the HTML app into the binary here. We keep the two function
//! signatures the daemon calls so the rest of the code stays close to upstream,
//! but nothing is embedded and every static path falls through to the API.

/// A stable page name sent with every reply. No page exists, so it never changes.
pub(super) fn page_version() -> &'static str {
    "cli"
}

/// No static files are served by this fork.
pub(super) fn static_file(_path: &str) -> Option<(&'static str, &'static [u8])> {
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_page_is_served() {
        assert!(static_file("/").is_none());
        assert!(static_file("/app.js").is_none());
        assert_eq!(page_version(), "cli");
    }
}

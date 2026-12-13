//! Render a song into a player-style MP4 by running the embedded renderer with the managed Python.
use super::Client;
use anyhow::{Context, Result, bail};
use std::{fs, path::PathBuf, process::Command};

const RENDERER: &str = include_str!(concat!(env!("OUT_DIR"), "/render-video.py"));

impl Client<'_> {
    pub(super) fn video(&self) -> Result<()> {
        let python = acemusic::runtime::ready_python()
            .or_else(|| std::env::var_os("ACEMUSIC_PYTHON").map(PathBuf::from))
            .context(
                "No usable Python: run `songforge setup`, or point ACEMUSIC_PYTHON at an \
                 interpreter that has numpy and Pillow",
            )?;
        let script = std::env::temp_dir().join(format!("songforge-render-video-{}.py", std::process::id()));
        fs::write(&script, RENDERER).with_context(|| format!("Could not write {}", script.display()))?;
        let mut command = Command::new(&python);
        command.arg(&script).arg(self.required("song"));
        for (name, flag) in [
            ("output", "--output"),
            ("fps", "--fps"),
            ("size", "--size"),
            ("title-card", "--title-card"),
            ("still", "--still"),
        ] {
            if let Some(value) = self.option(name) {
                command.arg(flag).arg(value);
            }
        }
        if let Ok(exe) = std::env::current_exe() {
            command.env("SONGFORGE_EXE", exe);
        }
        let status = command.status();
        let _ = fs::remove_file(&script);
        let status = status.with_context(|| format!("Could not run {}", python.display()))?;
        if !status.success() {
            bail!("Video rendering failed (exit code {:?})", status.code());
        }
        Ok(())
    }
}

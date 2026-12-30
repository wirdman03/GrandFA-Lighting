fn main() {
    println!("cargo:rerun-if-changed=platform/macos/Engine.plist");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("macos") {
        // Give the command-line binary its own purpose string. Pass each
        // linker argument separately so checkout paths may contain commas.
        for arg in [
            "-sectcreate",
            "__TEXT",
            "__info_plist",
            "platform/macos/Engine.plist",
        ] {
            println!("cargo:rustc-link-arg-bin=lanterne=-Xlinker");
            println!("cargo:rustc-link-arg-bin=lanterne={arg}");
        }
    }
}

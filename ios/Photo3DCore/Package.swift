// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Photo3DCore",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "Photo3DCore", targets: ["Photo3DCore"]),
    ],
    targets: [
        .target(name: "Photo3DCore"),
        .testTarget(name: "Photo3DCoreTests", dependencies: ["Photo3DCore"]),
    ]
)

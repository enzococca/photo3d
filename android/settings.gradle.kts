pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement { repositories { google(); mavenCentral(); maven { url = uri("https://s01.oss.sonatype.org/content/repositories/releases/") } } }
rootProject.name = "Photo3D"
include(":app")

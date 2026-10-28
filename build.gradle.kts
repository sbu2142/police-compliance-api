plugins {
    kotlin("jvm") version "2.2.20"
    kotlin("plugin.serialization") version "2.2.20"
    application
}

group = "org.example"
version = "1.0-SNAPSHOT"

repositories {
    mavenCentral()
}

dependencies {
    implementation("io.ktor:ktor-server-core-jvm:3.0.0")
    implementation("io.ktor:ktor-server-netty-jvm:3.0.0")

    implementation("io.ktor:ktor-server-content-negotiation-jvm:3.0.0")
    implementation("io.ktor:ktor-serialization-kotlinx-json-jvm:3.0.0")

    implementation("ch.qos.logback:logback-classic:1.4.14")
    implementation("com.mysql:mysql-connector-j:8.3.0")
    implementation("io.ktor:ktor-client-cio:3.0.0")
    implementation("com.zaxxer:HikariCP:5.1.0")
    testImplementation(kotlin("test"))
}
application{
    mainClass.set("org.example.com.example.ApplicationKt")
}

tasks.test {
    useJUnitPlatform()
}
package org.example.com.example
import com.zaxxer.hikari.HikariDataSource
import com.zaxxer.hikari.HikariConfig


    object Database {
        val dataSource: HikariDataSource by lazy {
            val config = HikariConfig().apply {
                driverClassName = "com.mysql.cj.jdbc.Driver"
                jdbcUrl = "jdbc:mysql://localhost:3306/policeRecords?useSSL=false&serverTimezone=UTC"
                username = "root"
                password = ""
                maximumPoolSize = 5
                isAutoCommit = false
                transactionIsolation = "TRANSACTION_REPEATABLE_READ"
            }
            HikariDataSource(config)
        }
    }



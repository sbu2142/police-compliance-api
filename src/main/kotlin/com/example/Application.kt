package org.example.com.example

import io.ktor.client.HttpClient
import io.ktor.http.HttpStatusCode
import io.ktor.server.engine.embeddedServer
import io.ktor.server.plugins.contentnegotiation.ContentNegotiation
import io.ktor.server.netty.Netty
import io.ktor.server.application.install
import io.ktor.serialization.kotlinx.json.json
import io.ktor.server.application.receiveType
import io.ktor.server.routing.routing
import io.ktor.server.routing.get
import io.ktor.server.response.respondText
import io.ktor.server.response.respond
import io.ktor.server.routing.post
import io.ktor.server.request.receive
import kotlin.random.Random
import io.ktor.client.engine.cio.CIO
import io.ktor.client.request.get
import io.ktor.client.call.body

val httpClient = HttpClient(CIO) {

}

fun main() {
    embeddedServer(Netty, port = 8080, host = "0.0.0.0") {
        install(ContentNegotiation) {
            json()
        }

        routing {
            get("/") {
                call.respondText("Immigration and Labour Compliance API (Police Module) is online.")
            }
            post("/records") {
                val request = call.receive<addCriminalRecord>()
                if (request.nationalID == null) {
                    call.respond(
                        HttpStatusCode.BadRequest,
                        ErrorResponse(message = "Invalid or missing required. National Id, Offense and Status fields")
                    )
                    return@post
                }
                val homeAffairsAPI = ""
                val homeAffairsResponse = httpClient.get(homeAffairsAPI).body<HomeAffairsRegisteredCitizen?>()
                if (homeAffairsResponse == null) {
                    call.respond(
                        HttpStatusCode.NotFound,
                        ErrorResponse(message = "National ID ${request.nationalID} returned nothing. Contact Home Affairs for more information.")
                    )
                    return@post
                }
                Database.dataSource.connection.use { connection ->

                    val recordID = (1..6).map {
                        Random.nextInt(0, 10)
                    }.joinToString("")
                    val finalID = "REC-$recordID"
                    val query =
                        "INSERT INTO criminalRecords (recordID, natID,fName, mName, lName, DOB, gender, nationality, height, weight, conviction, inditedSentence, criminalStatus) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"
                    connection.prepareStatement(query).use { statement ->
                        statement.setString(1, finalID)
                        statement.setLong(2, homeAffairsResponse.nationalID)
                        statement.setString(3, homeAffairsResponse.firstName)
                        statement.setString(4, homeAffairsResponse.middleName ?: "")
                        statement.setString(5, homeAffairsResponse.lastName)
                        statement.setString(6, homeAffairsResponse.dateOfBirth)
                        statement.setString(7, homeAffairsResponse.gender)
                        statement.setString(8, homeAffairsResponse.nationality)
                        statement.setDouble(9, homeAffairsResponse.height ?: 0.0)
                        statement.setDouble(10, homeAffairsResponse.weight ?: 0.0)
                        statement.setString(11, request.offense ?: "None")
                        statement.setString(12, request.inditedSentence)
                        statement.setString(13, request.status ?: "None")
                        statement.executeUpdate()
                    }

                }
                call.respond(
                    HttpStatusCode.Created,
                    ErrorResponse(message = "Criminal record created successfully.")
                )
            }
            post("/addWarrant") {
                val warrantRequest = call.receive<addPoliceWarrant>()
                if (warrantRequest.suspectID == null) {
                    call.respond(
                        HttpStatusCode.BadRequest,
                        ErrorResponse(message = "Suspect ID Number field cannot be empty")
                    )
                    return@post
                }

                Database.dataSource.connection.use { connection ->
                    val warrantIDRand = (1..6).map { Random.nextInt(0, 10) }.joinToString("")
                    val warrantID = "WAR-$warrantIDRand"


                    val warrantSQL =
                        "INSERT INTO warrants (warrantID, suspectID, description, dateIssued, issuedByCourt, warrantStatus) VALUES (?,?,?,?,?,?)"
                    connection.prepareStatement(warrantSQL).use { statement ->

                        statement.setString(1, warrantID)
                        statement.setLong(2, warrantRequest.suspectID)
                        statement.setString(3, warrantRequest.description ?: "")
                        statement.setString(4, warrantRequest.issued ?: "")
                        statement.setString(5, warrantRequest.issuedByCourt ?: "")
                        statement.setString(6, warrantRequest.status ?: "")
                        statement.executeUpdate()
                    }
                }
                call.respond(
                    HttpStatusCode.Created,
                    ErrorResponse(message = "Warrant data added successfully.")
                )
            }
            post("/addInspection") {
                //val inspectionRequest = call.receive<addInspection>()
                val violations = call.receive<addViolation>()
                if (violations.companyRegistrationNo == null) {
                    call.respond(
                        HttpStatusCode.BadRequest,
                        ErrorResponse(message = "Company ID field is mandatory!")

                    )
                    return@post

                }
                Database.dataSource.connection.use { connection ->
                    val inspectionID = (1..6).map {
                        Random.nextInt(0, 10)
                    }.joinToString("")
                    val finalID = "INS-$inspectionID"
                    val violationID=(1..6).map{
                        Random.nextInt(0,10)
                    }.joinToString("")
                    val violationCode = "VIO-$violationID"
                    val inspectionSQL =
                        "INSERT INTO companyInspections (companyRegNo, inspectionID, inspectorID, inspectionDate, statusOfInspection, violationCode) VALUES (?,?,?,?,?,?)"
                    connection.prepareStatement(inspectionSQL).use { statement ->
                        statement.setString(1, violations.companyRegistrationNo)
                        statement.setString(2, finalID)
                        statement.setLong(3, violations.inspectorID ?: 0)
                        statement.setString(4, violations.inspectionDate)
                        statement.setString(5, violations.status)
                        statement.setString(6, violationCode)
                        statement.executeUpdate()
                    }

                        val violationsSQL="INSERT INTO violations (violationID, companyReg, inspectorID, dateIssued, violationDescription, fine) VALUES (?,?,?,?,?,?)"
                        connection.prepareStatement(violationsSQL).use{
                            statement ->
                            statement.setString(1,violationCode)
                            statement.setString(2, violations.companyRegistrationNo)
                            statement.setLong(3, violations.inspectorID ?: 0)
                            statement.setString(4,violations.dateIssued)
                            statement.setDouble(5,violations.fineAmount ?: 0.00)
                            statement.executeUpdate()

                        }

                }
                call.respond(
                    HttpStatusCode.Created,
                    ErrorResponse(message = "Inspection and violation data added successfully.")
                )
            }
            get("/records/{id}") {
                val idParam = call.parameters["id"]?.toLongOrNull()
                    ?: return@get call.respondText(
                        "Invalid or missing national ID format",
                        status = HttpStatusCode.BadRequest
                    )

                val records = mutableListOf<CriminalRecord>()
                val warrants = mutableListOf<PoliceWarrant>()
                val violations = mutableListOf<Violation>()
                val companies = mutableListOf<Inspection>()
                val error = mutableListOf<ErrorResponse>()

                Database.dataSource.connection.use { connection ->
                    val recordQuery = "SELECT * FROM criminalRecords WHERE natID =?"
                    connection.prepareStatement(recordQuery).use { statement ->
                        statement.setLong(1, idParam)
                        val resultSet = statement.executeQuery()
                        while (resultSet.next()) {
                            records.add(
                                CriminalRecord(
                                    recordID = resultSet.getString("recordID"),
                                    nationalID = resultSet.getLong("natID"),
                                    offense = resultSet.getString("conviction"),
                                    dateRecorded = resultSet.getString("dateRecorded"),
                                    inditedSentence = resultSet.getString("inditedSentence"),
                                    status = resultSet.getString("criminalStatus")
                                )
                            )
                        }
                    }
                    val warrantQuery = "SELECT * FROM warrants WHERE suspectID =?"
                    connection.prepareStatement(warrantQuery).use { statement ->
                        statement.setLong(1, idParam)
                        val warrantResults = statement.executeQuery()
                        while (warrantResults.next()) {
                            warrants.add(
                                PoliceWarrant(
                                    warrantID = warrantResults.getString("warrantID"),
                                    nationalID = warrantResults.getLong("suspectID"),
                                    description = warrantResults.getString("description"),
                                    dateIssued = warrantResults.getString("dateIssued"),
                                    issuedByCourt = warrantResults.getString("issuedByCourt"),
                                    status = warrantResults.getString("warrantStatus")
                                )
                            )
                        }
                    }
                    val violationRequest = "SELECT * FROM violations WHERE companyReg = ?"
                    connection.prepareStatement(violationRequest).use { statement ->
                        statement.setLong(1, idParam)
                        val violationResults = statement.executeQuery()
                        while (violationResults.next()) {
                            violations.add(
                                Violation(
                                    violationID = violationResults.getString("violationID"),
                                    companyRegistrationNo = violationResults.getString("companyReg"),
                                    description = violationResults.getString("violationDescription"),
                                    fineAmount = violationResults.getDouble("fine"),
                                    dateIssued = violationResults.getString("dateIssued"),
                                    inspectorID = violationResults.getString("inspectorID")
                                )
                            )
                        }
                    }
                    val companyInspectionQuery = "SELECT * FROM companyInspections WHERE companyRegNo = ?"
                    connection.prepareStatement(companyInspectionQuery).use { statement ->
                        statement.setLong(1, idParam)
                        val queriedInspections = statement.executeQuery()
                        while (queriedInspections.next()) {
                            companies.add(
                                Inspection(
                                    inspectionID = queriedInspections.getString("inspectionID"),
                                    inspectorID = queriedInspections.getLong("inspectorID"),
                                    inspectionDate = queriedInspections.getString("inspectionDate"),
                                    status = queriedInspections.getString("statusOfInspection"),
                                    violationID = queriedInspections.getString("violationCode"),
                                    companyRegistrationNo = queriedInspections.getString("companyRegNo")
                                )
                            )
                        }
                    }
                }



                if (records.isNotEmpty() || warrants.isNotEmpty()) {
                    call.respond(
                        HttpStatusCode.OK,
                        PersonRecordResponse(
                            nationalID = idParam.toString(),
                            criminalRecords = records,
                            warrants = warrants
                        )
                    )
                } else {
                    call.respond(
                        HttpStatusCode.NotFound,
                        mapOf("message" to "No criminal records or warrants found for national ID: $idParam")
                    )
                }
                if (companies.isNotEmpty() || violations.isNotEmpty()) {
                    call.respond(
                        HttpStatusCode.OK,
                        violationResponse(
                            companyRegistrationNo = idParam.toString(),
                            violation = violations,
                            inspection = companies
                        )
                    )
                } else {
                    call.respond(
                        HttpStatusCode.NotFound, ErrorResponse(
                            message = error.toString()
                        )
                    )
                }

            }
        }
    }.start(wait = true)
}


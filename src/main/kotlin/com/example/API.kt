package org.example.com.example

import kotlinx.serialization.Serializable

@Serializable
data class CriminalRecord(
    val recordID: String,
    val nationalID: Long,
    val offense: String,
    val dateRecorded: String,
    val inditedSentence: String,
    val status: String
)
@Serializable
data class PoliceWarrant(
    val warrantID: String,
    val nationalID: Long? = 0,
    val status: String,
    val description: String,
    val issuedByCourt: String,
    val dateIssued: String
)
@Serializable
data class Inspection(
  val inspectionID: String,
    val companyRegistrationNo: String,
    val inspectorID: Long,
    val inspectionDate: String,
  val violationID: String? = "",
    val status: String
)
@Serializable
data class Violation(
    val violationID: String,
    val companyRegistrationNo: String? = null,
    val description: String,
    val fineAmount: Double,
    val dateIssued: String,
   val inspectorID: String
)
@Serializable
data class PersonRecordResponse(
    val nationalID: String,
    val criminalRecords: List<CriminalRecord>,
    val warrants: List<PoliceWarrant>
)
@Serializable
data class violationResponse(
    val companyRegistrationNo: String,
    val violation: List<Violation>,
    val inspection: List<Inspection>
)

@Serializable
data class ErrorResponse(
    val message: String
)
@Serializable
data class addCriminalRecord(
    val nationalID: Long?,
    val offense: String?,
    val inditedSentence: String?,
    val status: String?
)
@Serializable
data class addPoliceWarrant(
    val suspectID: Long?,
    val description: String?,
    val issued: String?,
    val issuedByCourt: String?,
    val status: String?
)
/*@Serializable
data class addInspection(
    val companyRegistrationNo: String?,
    val inspectorID: Long?,
    val inspectionDate: String?,
    val status: String?,
    val dateIssued: String?,
    val fineAmount: Double?,
    val violationCode: String?
)*/
@Serializable
data class addViolation(
    val companyRegistrationNo: String?,
    val description: String?,
    val fineAmount: Double?,
    val inspectorID: Long?,
    val violationID: String?,
    val status: String?,
    val inspectionDate: String?,
    val dateIssued: String?

)
@Serializable
data class HomeAffairsRegisteredCitizen(
    val nationalID: Long,
    val firstName: String,
    val middleName: String? = null,
    val lastName: String,
    val dateOfBirth: String,
    val gender: String,
    val nationality: String,
    val height: Double? = null,
    val weight: Double? = null
)
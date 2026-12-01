// Checks the Kotlin models against contracts/openapi.json, like ios/.../ContractTests.swift and `npm run gen`.
// If this fails after a backend change, regenerate the contract and update Models.kt to match.
package com.kineon.tremorkit

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.descriptors.elementNames
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Test
import java.io.File

@OptIn(ExperimentalSerializationApi::class)
class ContractTest {
    private val schemas: JsonObject by lazy {
        val path = System.getProperty("kineon.contract") ?: "../../contracts/openapi.json"
        val root = Json.parseToJsonElement(File(path).readText()).jsonObject
        root["components"]!!.jsonObject["schemas"]!!.jsonObject
    }

    private fun properties(schema: String): JsonObject {
        val s = assertNotNullAnd(schemas[schema], "$schema not in openapi.json").jsonObject
        return s["properties"]?.jsonObject ?: JsonObject(emptyMap())
    }

    private fun <T> assertNotNullAnd(v: T?, message: String): T {
        assertNotNull(message, v)
        return v!!
    }

    /** Every string enum value under a schema node (handles anyOf/null wrappers). */
    private fun enumValues(node: JsonElement): Set<String> = when (node) {
        is JsonObject -> {
            val own = (node["enum"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }?.toSet() ?: emptySet()
            own + node.values.flatMap { enumValues(it) }
        }
        is JsonArray -> node.flatMap { enumValues(it) }.toSet()
        else -> emptySet()
    }

    private fun enumNames(d: SerialDescriptor): Set<String> = d.elementNames.toSet()

    @Test
    fun modelKeysMatchContract() {
        for ((schema, serializer) in contractModels) {
            val wire = serializer.descriptor.elementNames.toSet()
            assertEquals("$schema keys differ from the contract", properties(schema).keys, wire)
        }
    }

    @Test
    fun enumsMatchContract() {
        assertEquals(enumValues(properties("ScoreResult")["activity"]!!), enumNames(Activity.serializer().descriptor))
        assertEquals(enumValues(properties("ScoreResult")["status"]!!), enumNames(ScoreStatus.serializer().descriptor))
        assertEquals(enumValues(properties("Report")["lang"]!!), enumNames(Lang.serializer().descriptor))
        assertEquals(enumValues(properties("DoseEvent")["tags"]!!), enumNames(DoseTag.serializer().descriptor))
        assertEquals(enumValues(properties("MotionWindow")["source"]!!), enumNames(Source.serializer().descriptor))
    }
}

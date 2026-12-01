// Simulator UI tests for the iPhone port of the Android patient work: on-device scoring (Kineon Patient Demo),
// the patient's trends, the guardian's live phone readings, and the illustrative relay in both directions.
// Each test seeds a signed-in state through launch arguments (the same UserDefaults keys the app saves).
// The guardian and relay tests need servers and are skipped unless the runner gets these (xcodebuild passes
// TEST_RUNNER_<NAME> as <NAME>): KINEON_UI_SERVER, KINEON_UI_GUARDIAN_TOKEN, KINEON_UI_PHONE_PID, KINEON_UI_RELAY.
import XCTest

final class KineonUITests: XCTestCase {
    private let env = ProcessInfo.processInfo.environment
    private let mainApp = "com.aniket.tremortrack"

    override func setUp() { continueAfterFailure = false }

    private func accountData(_ name: String) -> String {
        let json = #"{"name":"\#(name)","contact":"\#(name.lowercased())@example.invalid","method":"email","since":0}"#
        return "<" + json.utf8.map { String(format: "%02x", $0) }.joined() + ">"
    }

    private func patient(_ app: XCUIApplication, pid: String) {
        app.launchArguments = ["-account", accountData("Uitest"), "-setupDone", "YES", "-patientId", pid,
                               "-activeRole", "patient", "-serverURL", ""]
    }

    private func text(_ app: XCUIApplication, containing s: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", s)).firstMatch
    }

    private func scrollTo(_ e: XCUIElement, in app: XCUIApplication, tries: Int = 8) {
        var n = 0
        while !e.exists && n < tries { app.swipeUp(); n += 1 }
    }

    /// Part 2 + Part 1 (patient): the demo app scores a 30-second test on the phone and plots it in the trends.
    func testPatientDemoScoresOnThePhoneAndPlotsTrends() {
        let app = XCUIApplication()  // the host app: Kineon Patient Demo
        patient(app, pid: "ui-demo-\(UUID().uuidString.prefix(6))")
        app.launch()
        app.tabBars.buttons["Summary"].tap()
        let row = text(app, containing: "30-second tremor test")
        scrollTo(row, in: app)
        row.tap()
        XCTAssertTrue(text(app, containing: "On-device rules · Demo").waitForExistence(timeout: 5), "demo label missing")
        app.buttons["Start Test"].tap()
        XCTAssertTrue(app.buttons["Test Again"].waitForExistence(timeout: 70), "test never finished")
        let scored = text(app, containing: "Tremor score out of 100").exists || text(app, containing: "Not enough data").exists
        XCTAssertTrue(scored, "no result shown")
        XCTAssertFalse(text(app, containing: "Could not").exists)
        app.navigationBars.buttons.firstMatch.tap()

        app.tabBars.buttons["Tremor"].tap()
        let trends = text(app, containing: "Weekly tremor trends")
        scrollTo(trends, in: app)
        XCTAssertTrue(trends.waitForExistence(timeout: 5), "trends card missing")
        scrollTo(text(app, containing: "sensor windows scored this week"), in: app, tries: 3)
        XCTAssertTrue(text(app, containing: "1 of 1 sensor windows scored this week").exists
                      || text(app, containing: "0 of 1 sensor windows scored this week").exists, "the test is not in the trends")
        app.buttons["Monthly"].tap()
        XCTAssertTrue(text(app, containing: "Monthly tremor trends").waitForExistence(timeout: 3))

        app.tabBars.buttons["Account"].tap()
        XCTAssertTrue(text(app, containing: "Readings are scored and saved on this iPhone").waitForExistence(timeout: 5)
                      || { scrollTo(text(app, containing: "Readings are scored and saved"), in: app); return text(app, containing: "Readings are scored and saved").exists }())
        XCTAssertFalse(text(app, containing: "Clinic server").exists, "the demo shows server settings")
    }

    /// Part 1 (guardian): the normal app's guardian home shows the linked patient's latest live phone window.
    func testGuardianSeesTheLivePhoneReadingAndTrends() throws {
        guard let server = env["KINEON_UI_SERVER"], let token = env["KINEON_UI_GUARDIAN_TOKEN"], let pid = env["KINEON_UI_PHONE_PID"] else {
            throw XCTSkip("needs KINEON_UI_SERVER, KINEON_UI_GUARDIAN_TOKEN, KINEON_UI_PHONE_PID")
        }
        let app = XCUIApplication(bundleIdentifier: mainApp)
        app.launchArguments = ["-guardianAccount", accountData("Guardian"), "-activeRole", "guardian",
                               "-serverURL", server, "-serverToken", token, "-guardianPatient", pid]
        app.launch()
        XCTAssertTrue(text(app, containing: "Live phone readings").waitForExistence(timeout: 15), "card missing")
        let samples = text(app, containing: "samples at")
        XCTAssertTrue(samples.waitForExistence(timeout: 15), "no live reading shown")
        let trends = text(app, containing: "Weekly tremor trends")
        scrollTo(trends, in: app)
        XCTAssertTrue(trends.exists, "guardian trends missing")
        XCTAssertTrue(text(app, containing: "Includes illustrative history").exists, "illustrative history missing")
    }

    /// Part 3 (guardian): the relay card connects and shows the demo sample a Mac peer sends.
    func testGuardianRelayCardReceivesTheDemoSample() throws {
        guard env["KINEON_UI_RELAY"] != nil else { throw XCTSkip("needs the relay peer (KINEON_UI_RELAY)") }
        let app = XCUIApplication(bundleIdentifier: mainApp)
        app.launchArguments = ["-guardianAccount", accountData("Guardian"), "-activeRole", "guardian", "-serverURL", ""]
        app.launch()
        let card = text(app, containing: "Illustrative live relay")
        scrollTo(card, in: app)
        XCTAssertTrue(card.waitForExistence(timeout: 10), "relay card missing")
        XCTAssertTrue(text(app, containing: "Demo score 1.25").waitForExistence(timeout: 40), "no sample received")
        XCTAssertTrue(text(app, containing: "Receipt recorded").waitForExistence(timeout: 10), "no receipt")
    }

    /// Part 3 (patient): a completed live-recording window sends the demo sample to a listening Mac peer.
    func testPatientRelaySendsTheSampleFromALiveRecording() throws {
        guard env["KINEON_UI_RELAY"] != nil else { throw XCTSkip("needs the relay peer (KINEON_UI_RELAY)") }
        let app = XCUIApplication()
        patient(app, pid: "ui-relay-\(UUID().uuidString.prefix(6))")
        app.launch()
        app.tabBars.buttons["Account"].tap()
        let status = text(app, containing: "Illustrative live relay")
        scrollTo(status, in: app)
        XCTAssertTrue(status.waitForExistence(timeout: 10), "relay section missing")
        XCTAssertTrue(app.staticTexts["Connected"].waitForExistence(timeout: 15), "relay not connected")
        app.tabBars.buttons["Tremor"].tap()
        app.buttons["Start Live Recording"].tap()
        sleep(14)  // one 10-second window
        app.buttons["Stop"].tap()
        app.tabBars.buttons["Account"].tap()
        scrollTo(status, in: app)
        XCTAssertTrue(app.staticTexts["Sample forwarded"].waitForExistence(timeout: 10), "sample not forwarded")
    }
}

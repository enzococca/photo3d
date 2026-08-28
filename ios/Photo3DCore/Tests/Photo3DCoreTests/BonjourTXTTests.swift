import Testing
@testable import Photo3DCore

@Suite struct BonjourTXTTests {
    @Test func parsesCommaSeparatedAddresses() {
        #expect(BonjourTXT.addresses(from: "172.16.13.84,172.20.10.2") == ["172.16.13.84", "172.20.10.2"])
    }

    @Test func trimsAndDeduplicates() {
        #expect(BonjourTXT.addresses(from: " 10.0.0.1 , 10.0.0.1,,10.0.0.2 ") == ["10.0.0.1", "10.0.0.2"])
    }

    @Test func missingValueGivesEmptyList() {
        #expect(BonjourTXT.addresses(from: nil).isEmpty)
        #expect(BonjourTXT.addresses(from: "").isEmpty)
    }
}

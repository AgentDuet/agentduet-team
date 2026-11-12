import Foundation

/// AgentDuet Team records calls without speech recognition or AI.
enum Edition {
    static let calls = true
    static let product = "AgentDuet Team"
    static let homeName = ".agentduet-team"
    static let launchAgentLabel = "com.b3networks.agentduet-team"
    static var appName: String {
        Bundle.main.object(forInfoDictionaryKey: "CFBundleName") as? String ?? product
    }
    static let kept = "recordings"
    static let notInLogs = "Recordings and passwords are not included."
}

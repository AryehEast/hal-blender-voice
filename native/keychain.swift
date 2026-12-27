// SPDX-License-Identifier: GPL-3.0-or-later
import Foundation
import Security
let service = "com.artifact.halvoice.openai"
let account = "Blender Voice"
let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service, kSecAttrAccount as String: account]
guard CommandLine.arguments.count == 2 else { exit(2) }
switch CommandLine.arguments[1] {
case "read":
    var request = query
    request[kSecReturnData as String] = true
    request[kSecMatchLimit as String] = kSecMatchLimitOne
    var result: CFTypeRef?
    let status = SecItemCopyMatching(request as CFDictionary, &result)
    guard status == errSecSuccess, let data = result as? Data else { exit(1) }
    FileHandle.standardOutput.write(data)
case "save":
    let data = FileHandle.standardInput.readDataToEndOfFile()
    guard !data.isEmpty, data.count < 4096 else { exit(2) }
    let status = SecItemUpdate(query as CFDictionary, [kSecValueData as String: data] as CFDictionary)
    if status == errSecItemNotFound {
        var entry = query
        entry[kSecValueData as String] = data
        guard SecItemAdd(entry as CFDictionary, nil) == errSecSuccess else { exit(1) }
    } else if status != errSecSuccess { exit(1) }
case "forget":
    let s = SecItemDelete(query as CFDictionary)
    guard s == errSecSuccess || s == errSecItemNotFound else { exit(1) }
default: exit(2)
}

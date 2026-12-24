export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
cd ~/.appium/node_modules/appium-xcuitest-driver/node_modules/appium-webdriveragent

# Booted している Simulator の UDID を使う
UDID=8CC7D37B-869F-422D-8F5A-56418EA89B72
xcodebuild \
  -project WebDriverAgent.xcodeproj \
  -scheme WebDriverAgentRunner \
  -destination "id=$UDID" \
  -derivedDataPath "$HOME/WDA-DerivedData" \
  test
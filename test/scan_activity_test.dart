import 'dart:convert';
import 'dart:io';

import 'package:fabricare/models/scan_result.dart';
import 'package:fabricare/services/auth_api_service.dart';
import 'package:fabricare/services/fabricare_api_service.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<void> signIn(String? token) async {
    SharedPreferences.setMockInitialValues(
        {if (token != null) 'fabricare_auth_token': token});
    await AuthApiService.instance.loadStoredToken();
  }

  tearDown(() => signIn(null));

  test('analysis names the signed-in account; photo checks do not', () async {
    final directory = await Directory.systemTemp.createTemp('scan-activity');
    addTearDown(() => directory.delete(recursive: true));
    final photo = await File('${directory.path}/front.jpg').writeAsBytes([1]);
    final images = [ScanImage(view: 'front', path: photo.path)];
    final sent = <String, String?>{};
    Future<void> scan() => http.runWithClient(() async {
          for (final call in [
            () => FabricCareApiService.instance.analyzeImages(images),
            () => FabricCareApiService.instance.checkQuality(images),
          ]) {
            await expectLater(call(), throwsA(isA<ScanApiException>()));
          }
        }, () => MockClient((request) async {
              sent[request.url.pathSegments.last] =
                  request.headers['authorization'];
              return http.Response('{"error":"stop"}', 400);
            }));

    await signIn('tok');
    await scan();
    expect(sent, {'hybrid': 'Bearer tok', 'quality': null});
    await signIn(null);
    await scan();
    expect(sent, {'hybrid': null, 'quality': null});
  });

  test('deletions are reported once signed in and never throw', () async {
    final bodies = <Object?>[];
    var status = 200;
    Future<void> report({bool cleared = false}) => http.runWithClient(
        () => AuthApiService.instance.reportScansDeleted(cleared ? 3 : 1,
            fabricType: cleared ? null : 'cotton', cleared: cleared),
        () => MockClient((request) async {
              expect(request.url.path, endsWith('/scans/deleted'));
              expect(request.headers['authorization'], 'Bearer tok');
              bodies.add(jsonDecode(request.body));
              return http.Response('{}', status);
            }));

    await report();
    expect(bodies, isEmpty);
    await signIn('tok');
    await report();
    await report(cleared: true);
    expect(bodies, [
      {'count': 1, 'fabric_type': 'cotton'},
      {'count': 3, 'cleared': true},
    ]);
    status = 500;
    await report();
  });
}

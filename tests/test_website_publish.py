from pathlib import Path
import tempfile
import json
from unittest.mock import patch
import unittest

from vault.website_publish import CACHE_CONTROL, SITE_OWNER, WebsiteBucket, collect_site, verify_origin, publish


class WebsitePublishTests(unittest.TestCase):
    def test_origin_must_match_existing_hostname_and_bucket(self):
        config = {'Aliases': {'Items': ['dotnet-vault.fis.bm']}, 'DefaultRootObject': '',
                  'DefaultCacheBehavior': {'TargetOriginId': 'origin'},
                  'Origins': {'Items': [{'Id': 'origin', 'DomainName': 'test-debs.s3.us-east-1.amazonaws.com', 'OriginPath': ''}]}}
        verify_origin(config, 'test-debs', 'dotnet-vault.fis.bm')
        with self.assertRaises(ValueError):
            verify_origin(config, 'private-source', 'dotnet-vault.fis.bm')
        config['DefaultRootObject'] = 'other-site.html'
        with self.assertRaises(ValueError):
            verify_origin(config, 'test-debs', 'dotnet-vault.fis.bm')

    def test_bundle_identity_and_private_material_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'index.html').write_text('<html>site</html>')
            (root / 'compatibility.html').write_text('<html>matrix</html>')
            (root / 'results.json').write_text('{}')
            (root / 'README.md').write_text('Site maintenance guide')
            (root / 'homepage.html').write_text('<p>Homepage template</p>')
            (root / 'install.sh').write_text('#!/bin/sh\n')
            files, first = collect_site(root)
            self.assertEqual([entry['file'] for entry in files],
                             ['compatibility.html', 'index.html', 'install.sh', 'results.json'])
            (root / 'index.html').write_text('<html>new site</html>')
            self.assertNotEqual(first, collect_site(root)[1])
            (root / 'secret.asc').write_text('private')
            with self.assertRaises(ValueError):
                collect_site(root)
            (root / 'secret.asc').unlink()
            (root / 'other.sh').write_text('#!/bin/sh\n')
            with self.assertRaises(ValueError):
                collect_site(root)
            (root / 'other.sh').unlink()
            (root / 'apt').mkdir()
            misplaced = root / 'apt' / 'results.json'
            misplaced.write_text('{}')
            with self.assertRaisesRegex(ValueError, 'Unexpected website artifact'):
                collect_site(root)
            misplaced.unlink()
            (root / 'log.txt').write_text('-----BEGIN PGP PRIVATE KEY BLOCK-----')
            with self.assertRaises(ValueError):
                collect_site(root)

    def test_publish_updates_stable_paths_after_assets_and_changes_only_default_root(self):
        events = []
        config = {'Aliases': {'Items': ['dotnet-vault.fis.bm']}, 'DefaultRootObject': '',
                  'DefaultCacheBehavior': {'TargetOriginId': 'origin', 'preserve': 'APT behavior'},
                  'Origins': {'Items': [{'Id': 'origin', 'DomainName': 'test-debs.s3.us-east-1.amazonaws.com', 'OriginPath': ''}]}}
        class Store(WebsiteBucket):
            def __init__(self):
                super().__init__('test-debs', 'test')
                self.records = {'index.html': {'Metadata': {'site': SITE_OWNER}, 'ETag': 'old-root'}}

            def head(self, key):
                return self.records.get(key)

            def call(self, operation, **options):
                self_test.assertEqual(operation, 'put-object')
                key = options['key']
                if key == 'index.html':
                    self_test.assertEqual(options['if_match'], 'old-root')
                else:
                    self_test.assertEqual(options['if_none_match'], '*')
                body = Path(options['body'])
                events.append(('put', key))
                self_test.assertNotIn('<base', body.read_text())
                self.records[key] = {
                    'ChecksumSHA256': options['checksum_sha256'], 'ContentLength': body.stat().st_size,
                    'VersionId': 'version', 'ServerSideEncryption': options['server_side_encryption'],
                    'Metadata': {'site': options['metadata'].split('=', 1)[1]},
                    'ContentType': options['content_type'], 'CacheControl': options['cache_control'],
                    'ETag': 'current',
                }

        self_test = self
        store = Store()
        def cf(profile, operation, **options):
            if operation == 'get-distribution-config':
                return {'DistributionConfig': json.loads(json.dumps(config)), 'ETag': 'configuration-etag'}
            if operation == 'update-distribution':
                updated = json.loads(Path(options['distribution_config'].removeprefix('file://')).read_text())
                self.assertEqual(updated, dict(config, DefaultRootObject='index.html'))
                self.assertEqual(options['if_match'], 'configuration-etag')
                events.append(('configuration', operation))
                return {}
            self.assertEqual(operation, 'create-invalidation')
            paths = json.loads(options['invalidation_batch'])['Paths']
            self.assertEqual(paths['Quantity'], len(paths['Items']))
            self.assertEqual(set(paths['Items']), {'/', '/index.html', '/compatibility.html',
                                                  '/results.json', '/cases/*', '/logs/*'})
            return {'Invalidation': {'Id': 'invalidation'}}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'index.html').write_text('<html><a href="compatibility.html">matrix</a></html>')
            (root / 'compatibility.html').write_text('<html><a href="#armhf">armhf</a></html>')
            (root / 'results.json').write_text('{}')
            with patch('vault.website_publish.cloudfront', side_effect=cf):
                result = publish(root, store, 'distribution', workers=12)
                self.assertEqual(events, [('put', 'results.json'), ('put', 'compatibility.html'),
                                          ('put', 'index.html'), ('configuration', 'update-distribution')])
                events.clear()
                publish(root, store, 'distribution')
                self.assertEqual(events, [('configuration', 'update-distribution')])
            self.assertEqual(store.records['compatibility.html']['CacheControl'], CACHE_CONTROL)
            self.assertEqual(result['compatibility_url'], 'https://dotnet-vault.fis.bm/compatibility.html')
            self.assertEqual(result['status'], 'uploaded-awaiting-edge-verification')

    def test_asset_failure_leaves_both_pages_in_place(self):
        config = {'Aliases': {'Items': ['dotnet-vault.fis.bm']}, 'DefaultRootObject': 'index.html',
                  'DefaultCacheBehavior': {'TargetOriginId': 'origin'},
                  'Origins': {'Items': [{'Id': 'origin', 'DomainName': 'test-debs.s3.us-east-1.amazonaws.com'}]}}
        class Store:
            bucket, profile = 'test-debs', 'test'
            def head(self, key):
                return {'Metadata': {'site': SITE_OWNER}, 'ETag': 'old-root'}

            def update(self, path, key, sha256):
                self_test.assertEqual(key, 'results.json')
                raise ValueError('Remote checksum verification failed')

        self_test = self
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'index.html').write_text('<html><head></head></html>')
            (root / 'compatibility.html').write_text('<html>matrix</html>')
            (root / 'results.json').write_text('{}')
            with patch('vault.website_publish.cloudfront', return_value={'DistributionConfig': config}) as cf:
                with self.assertRaisesRegex(ValueError, 'checksum verification failed'):
                    publish(root, Store(), 'distribution', workers=12)
                cf.assert_called_once_with('test', 'get-distribution-config', id='distribution')

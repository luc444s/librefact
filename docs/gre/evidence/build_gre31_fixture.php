<?php

declare(strict_types=1);

/**
 * Regenera los fixtures 31 de evidencia:
 * - gre31-raw-greenter.xml: salida directa de Greenter 5.5 (demuestra GAP-16).
 * - gre31-max.xml / gre31-max-signed.xml: salida del builder 0061 (gaps cerrados).
 *
 * Uso:
 *   php docs/gre/evidence/build_gre31_fixture.php
 *
 * Requiere el autoload y el factory de certificado sintético del adaptador.
 */

$root = dirname(__DIR__, 3);
require $root.'/services/greenter-adapter/vendor/autoload.php';
require $root.'/services/greenter-adapter/tests/CertificateTestFactory.php';

use Greenter\Xml\Builder\DespatchBuilder;
use Librefact\GreenterAdapter\Gre\Gre31DespatchBuilder;
use Librefact\GreenterAdapter\Gre\Gre31DespatchMapper;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;

$payload = json_decode(
    (string) file_get_contents($root.'/services/greenter-adapter/tests/fixtures/gre31_transportista_minimal.json'),
    true,
    512,
    JSON_THROW_ON_ERROR
);

// Fixture maximal: añade los escenarios condicionales que el builder 0061 debe
// cubrir (subcontratador, pagador y anotación).
$payload['subcontractor'] = [
    'doc_type' => '6',
    'doc_number' => '20555555555',
    'name' => 'SUBCONTRATISTA PRUEBA SAC',
];
$payload['payer'] = [
    'doc_type' => '6',
    'doc_number' => '20444444444',
    'name' => 'PAGADOR PRUEBA SAC',
];
$payload['annotation'] = 'ANOTACION SINTETICA DE BIENES';
$payload['shipment']['indicators'][] = 'SUNAT_Envio_IndicadorTrasporteSubcontratado';
$payload['shipment']['indicators'][] = 'SUNAT_Envio_IndicadorPagadorFlete_Tercero';

$document = (new Gre31DespatchMapper())->map($payload);
$fixture = CertificateTestFactory::make('test-p12-password');
$pem = $fixture['certificate_pem']."\n".$fixture['private_key_pem'];
$signer = new EmitDocumentXmlSigner();
$dir = __DIR__.'/fixtures';

$raw = (string) (new DespatchBuilder())->build($document);
file_put_contents($dir.'/gre31-raw-greenter.xml', $raw);
file_put_contents($dir.'/gre31-raw-greenter-signed.xml', $signer->sign($raw, $pem));

$full = (string) (new Gre31DespatchBuilder())->build($document);
file_put_contents($dir.'/gre31-max.xml', $full);
file_put_contents($dir.'/gre31-max-signed.xml', $signer->sign($full, $pem));

echo "fixtures regenerated\n";

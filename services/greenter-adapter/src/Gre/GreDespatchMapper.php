<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use DateTime;
use DateTimeZone;
use Greenter\Model\Client\Client;
use Greenter\Model\Company\Company;
use Greenter\Model\Despatch\Despatch;
use Greenter\Model\Despatch\DespatchDetail;
use Greenter\Model\Despatch\Direction;
use Greenter\Model\Despatch\Driver;
use Greenter\Model\Despatch\Shipment;
use Greenter\Model\Despatch\Transportist;
use Greenter\Model\Despatch\Vehicle;
use Greenter\Model\TimeZonePe;

/**
 * Maps an internal GRE Remitente 09 payload to the public Greenter model.
 *
 * The mapper is pure: it never touches credentials, the filesystem or SUNAT.
 */
final class GreDespatchMapper
{
    private const TYPES = ['09', '31'];
    private const SERIES_PATTERN = '/^[TV][0-9]{3}$/';
    private const VEHICLE_INDICATORS = [
        'SUNAT_Envio_IndicadorTrasladoVehiculoM1L',
        'SUNAT_Envio_IndicadorVehiculoConductoresTransp',
    ];

    /**
     * @param array<string, mixed> $payload
     * @return array<int, array{code:string,message:string}>
     */
    public function validate(array $payload): array
    {
        if ((string) ($payload['document_type'] ?? '') === '31') {
            return (new Gre31DespatchMapper())->validate($payload);
        }

        $errors = [];
        $required = ['environment', 'issuer_ruc', 'document_type', 'series', 'number', 'issue_date', 'recipient', 'shipment', 'items'];
        foreach ($required as $field) {
            if (!array_key_exists($field, $payload) || $payload[$field] === '' || $payload[$field] === null) {
                $errors[] = ['code' => 'MISSING_FIELD', 'message' => 'Falta el campo obligatorio: '.$field];
            }
        }

        $type = (string) ($payload['document_type'] ?? '');
        if ($type !== '' && !in_array($type, self::TYPES, true)) {
            $errors[] = ['code' => 'INVALID_DOCUMENT_TYPE', 'message' => 'El tipo de guía debe ser 09 o 31.'];
        }

        $ruc = (string) ($payload['issuer_ruc'] ?? '');
        if ($ruc !== '' && preg_match('/^[0-9]{11}$/', $ruc) !== 1) {
            $errors[] = ['code' => 'INVALID_ISSUER_RUC', 'message' => 'El RUC emisor debe tener 11 dígitos.'];
        }

        $series = (string) ($payload['series'] ?? '');
        if ($series !== '' && preg_match(self::SERIES_PATTERN, $series) !== 1) {
            $errors[] = ['code' => 'INVALID_SERIES', 'message' => 'La serie GRE debe tener el formato T### o V###.'];
        }
        if ($series !== '' && $type === '09' && strpos($series, 'T') !== 0) {
            $errors[] = ['code' => 'INVALID_SERIES', 'message' => 'El tipo 09 requiere una serie T###.'];
        }
        if ($series !== '' && $type === '31' && strpos($series, 'V') !== 0) {
            $errors[] = ['code' => 'INVALID_SERIES', 'message' => 'El tipo 31 requiere una serie V###.'];
        }

        $number = $payload['number'] ?? null;
        if (!is_int($number) && !(is_string($number) && ctype_digit($number))) {
            $errors[] = ['code' => 'INVALID_NUMBER', 'message' => 'El correlativo GRE debe ser un entero positivo.'];
        } elseif ((int) $number < 1) {
            $errors[] = ['code' => 'INVALID_NUMBER', 'message' => 'El correlativo GRE debe ser mayor que cero.'];
        }

        $recipient = $payload['recipient'] ?? null;
        if (!is_array($recipient)) {
            $errors[] = ['code' => 'INVALID_RECIPIENT', 'message' => 'El destinatario GRE es obligatorio.'];
        } else {
            foreach (['doc_type', 'doc_number', 'name'] as $field) {
                if (!isset($recipient[$field]) || trim((string) $recipient[$field]) === '') {
                    $errors[] = ['code' => 'INVALID_RECIPIENT', 'message' => 'El destinatario requiere '.$field.'.'];
                }
            }
            $document = (string) ($recipient['doc_number'] ?? '');
            if ($document !== '' && preg_match('/^[0-9]{8,11}$/', $document) !== 1) {
                $errors[] = ['code' => 'INVALID_RECIPIENT', 'message' => 'El documento del destinatario no es válido.'];
            }
        }

        $shipment = $payload['shipment'] ?? null;
        if (!is_array($shipment)) {
            $errors[] = ['code' => 'INVALID_SHIPMENT', 'message' => 'El traslado GRE es obligatorio.'];
        } else {
            foreach (['transfer_code', 'transfer_mode', 'transfer_date', 'weight_total', 'weight_unit', 'departure', 'arrival'] as $field) {
                if (!isset($shipment[$field]) || $shipment[$field] === '' || $shipment[$field] === null) {
                    $errors[] = ['code' => 'INVALID_SHIPMENT', 'message' => 'El traslado requiere '.$field.'.'];
                }
            }
            foreach (['departure', 'arrival'] as $direction) {
                $value = $shipment[$direction] ?? null;
                if (!is_array($value) || !isset($value['ubigeo']) || preg_match('/^[0-9]{6}$/', (string) $value['ubigeo']) !== 1) {
                    $errors[] = ['code' => 'INVALID_SHIPMENT', 'message' => 'El ubigeo de '.$direction.' debe tener 6 dígitos.'];
                }
            }
        }

        $items = $payload['items'] ?? null;
        if (!is_array($items) || $items === []) {
            $errors[] = ['code' => 'INVALID_ITEMS', 'message' => 'La guía requiere al menos un bien trasladado.'];
        }

        return $errors;
    }

    /**
     * @param array<string, mixed> $payload
     */
    public function map(array $payload): Despatch
    {
        if ((string) ($payload['document_type'] ?? '') === '31') {
            return (new Gre31DespatchMapper())->map($payload);
        }

        $company = (new Company())
            ->setRuc((string) $payload['issuer_ruc'])
            ->setRazonSocial((string) ($payload['issuer_name'] ?? 'EMISOR PRUEBA SAC'));

        $recipient = $payload['recipient'];
        $client = (new Client())
            ->setTipoDoc((string) $recipient['doc_type'])
            ->setNumDoc((string) $recipient['doc_number'])
            ->setRznSocial((string) $recipient['name']);

        $shipment = $payload['shipment'];
        $departure = $shipment['departure'];
        $arrival = $shipment['arrival'];
        $envio = (new Shipment())
            ->setCodTraslado((string) $shipment['transfer_code'])
            ->setModTraslado((string) $shipment['transfer_mode'])
            ->setFecTraslado(new DateTime((string) $shipment['transfer_date']))
            ->setPesoTotal((float) $shipment['weight_total'])
            ->setUndPesoTotal((string) $shipment['weight_unit'])
            ->setPartida(new Direction((string) $departure['ubigeo'], (string) ($departure['address'] ?? 'PARTIDA PRUEBA')))
            ->setLlegada(new Direction((string) $arrival['ubigeo'], (string) ($arrival['address'] ?? 'LLEGADA PRUEBA')));

        if (isset($shipment['delivery_date']) && trim((string) $shipment['delivery_date']) !== '') {
            $envio->setFecEntregaBienes(new DateTime(
                substr(trim((string) $shipment['delivery_date']), 0, 10).' 00:00:00',
                new DateTimeZone(TimeZonePe::DEFAULT)
            ));
        }

        if (!$this->omitsVehicle($shipment) && isset($payload['vehicle']) && is_array($payload['vehicle'])) {
            $vehicle = (new Vehicle())->setPlaca((string) $payload['vehicle']['plate']);
            if (isset($payload['vehicle']['circulation']) && trim((string) $payload['vehicle']['circulation']) !== '') {
                $vehicle->setNroCirculacion((string) $payload['vehicle']['circulation']);
            }
            if (isset($payload['vehicle']['authorization']) && trim((string) $payload['vehicle']['authorization']) !== '') {
                $vehicle->setNroAutorizacion((string) $payload['vehicle']['authorization']);
                $vehicle->setCodEmisor((string) $payload['vehicle']['authorization_entity']);
            }
            $envio->setVehiculo($vehicle);
        }
        if (isset($payload['driver']) && is_array($payload['driver'])) {
            $envio->setChoferes([
                (new Driver())
                    ->setTipo('Principal')
                    ->setTipoDoc((string) $payload['driver']['doc_type'])
                    ->setNroDoc((string) $payload['driver']['doc_number'])
                    ->setNombres((string) $payload['driver']['first_name'])
                    ->setApellidos((string) $payload['driver']['family_name'])
                    ->setLicencia((string) $payload['driver']['license']),
            ]);
        }

        if ($this->emitsCarrier($shipment) && isset($payload['carrier']) && is_array($payload['carrier'])) {
            $carrier = $payload['carrier'];
            if (isset($carrier['doc_type'], $carrier['doc_number'])
                && trim((string) $carrier['doc_type']) !== ''
                && trim((string) $carrier['doc_number']) !== '') {
                $transportista = (new Transportist())
                    ->setTipoDoc((string) $carrier['doc_type'])
                    ->setNumDoc((string) $carrier['doc_number'])
                    ->setRznSocial((string) ($carrier['name'] ?? ''));
                if (isset($carrier['mtc']) && trim((string) $carrier['mtc']) !== '') {
                    $transportista->setNroMtc((string) $carrier['mtc']);
                }
                $envio->setTransportista($transportista);
            }
        }

        $details = [];
        foreach ($payload['items'] as $item) {
            $details[] = (new DespatchDetail())
                ->setCodigo((string) ($item['code'] ?? 'P001'))
                ->setDescripcion((string) ($item['description'] ?? 'BIEN DE PRUEBA'))
                ->setCantidad((float) ($item['quantity'] ?? 1))
                ->setUnidad((string) ($item['unit'] ?? 'NIU'));
        }

        return (new Despatch())
            ->setVersion('2022')
            ->setTipoDoc((string) $payload['document_type'])
            ->setSerie((string) $payload['series'])
            ->setCorrelativo((string) $payload['number'])
            ->setFechaEmision(new DateTime((string) $payload['issue_date']))
            ->setCompany($company)
            ->setDestinatario($client)
            ->setEnvio($envio)
            ->setDetails($details);
    }

    /**
     * SUNAT rule 3347 forbids CarrierParty in GRE 09 modalidad 02 (private
     * transport). The legacy ERP sends carrier data anyway, so the mapper
     * only emits the carrier for modalidad 01 (public transport).
     *
     * @param array<string, mixed> $shipment
     */
    private function emitsCarrier(array $shipment): bool
    {
        return (string) ($shipment['transfer_mode'] ?? '') === '01';
    }

    /**
     * SUNAT rule 3354 forbids the vehicle in GRE 09 modalidad 01 unless one of
     * the vehicle indicators is present.
     *
     * @param array<string, mixed> $shipment
     */
    private function omitsVehicle(array $shipment): bool
    {
        if ((string) ($shipment['transfer_mode'] ?? '') !== '01') {
            return false;
        }

        $indicators = array_map('strval', (array) ($shipment['indicators'] ?? []));

        return array_intersect(self::VEHICLE_INDICATORS, $indicators) === [];
    }
}

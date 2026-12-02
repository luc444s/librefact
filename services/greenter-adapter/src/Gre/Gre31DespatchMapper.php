<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use DateTime;
use DateTimeZone;
use Greenter\Model\Client\Client;
use Greenter\Model\Company\Company;
use Greenter\Model\Despatch\AdditionalDoc;
use Greenter\Model\Despatch\Autorizacion;
use Greenter\Model\Despatch\DespatchDetail;
use Greenter\Model\Despatch\Direction;
use Greenter\Model\Despatch\Driver;
use Greenter\Model\Despatch\Shipment;
use Greenter\Model\Despatch\Transportist;
use Greenter\Model\Despatch\Vehicle;
use Greenter\Model\Sale\DetailAttribute;
use Greenter\Model\TimeZonePe;

/**
 * Pure mapper and validator for GRE Transportista 31.
 *
 * It reuses Greenter models and only fills the nodes that Greenter 5.5 does
 * not emit. It never signs, talks to SUNAT or touches the filesystem.
 */
final class Gre31DespatchMapper
{
    public const INDICATORS = [
        'SUNAT_Envio_IndicadorTransbordoProgramado',
        'SUNAT_Envio_IndicadorRetornoVehiculoEnvaseVacio',
        'SUNAT_Envio_IndicadorRetornoVehiculoVacio',
        'SUNAT_Envio_IndicadorTrasporteSubcontratado',
        'SUNAT_Envio_IndicadorPagadorFlete_Remitente',
        'SUNAT_Envio_IndicadorPagadorFlete_Subcontratador',
        'SUNAT_Envio_IndicadorPagadorFlete_Tercero',
        'SUNAT_Envio_IndicadorTrasladoTotal',
    ];

    private const PAYER_PREFIX = 'SUNAT_Envio_IndicadorPagadorFlete_';
    private const SUBCONTRACT = 'SUNAT_Envio_IndicadorTrasporteSubcontratado';
    private const PAYER_THIRD = 'SUNAT_Envio_IndicadorPagadorFlete_Tercero';

    /**
     * @param array<string, mixed> $payload
     * @return array<int, array{code:string,message:string}>
     */
    public function validate(array $payload): array
    {
        $errors = [];
        $required = [
            'environment', 'issuer_ruc', 'issuer_name', 'document_type', 'series',
            'number', 'issue_date', 'recipient', 'sender', 'shipment', 'items',
        ];
        foreach ($required as $field) {
            if (!array_key_exists($field, $payload) || $payload[$field] === '' || $payload[$field] === null) {
                $errors[] = ['code' => 'MISSING_FIELD', 'message' => 'Falta el campo obligatorio: '.$field];
            }
        }

        if ((string) ($payload['document_type'] ?? '') !== '31') {
            $errors[] = ['code' => 'INVALID_DOCUMENT_TYPE', 'message' => 'GRE Transportista requiere tipo 31.'];
        }
        $ruc = (string) ($payload['issuer_ruc'] ?? '');
        if (preg_match('/^[0-9]{11}$/', $ruc) !== 1) {
            $errors[] = ['code' => 'INVALID_ISSUER_RUC', 'message' => 'El RUC emisor debe tener 11 dígitos.'];
        }
        $series = (string) ($payload['series'] ?? '');
        if (preg_match('/^V[0-9]{3}$/', $series) !== 1) {
            $errors[] = ['code' => 'INVALID_SERIES', 'message' => 'El tipo 31 requiere una serie V###.'];
        }
        $number = $payload['number'] ?? null;
        if (!is_int($number) && !(is_string($number) && ctype_digit($number))) {
            $errors[] = ['code' => 'INVALID_NUMBER', 'message' => 'El correlativo GRE debe ser un entero positivo.'];
        } elseif ((int) $number < 1) {
            $errors[] = ['code' => 'INVALID_NUMBER', 'message' => 'El correlativo GRE debe ser mayor que cero.'];
        }
        foreach (['issue_date'] as $field) {
            if (!isset($payload[$field]) || preg_match('/^\d{4}-\d{2}-\d{2}/', (string) $payload[$field]) !== 1) {
                $errors[] = ['code' => 'INVALID_DATE', 'message' => 'La fecha '.$field.' no es válida.'];
            }
        }

        foreach (['recipient', 'sender'] as $party) {
            $this->validateParty($errors, $payload, $party, true);
        }
        foreach (['subcontractor', 'payer'] as $party) {
            if (isset($payload[$party])) {
                $this->validateParty($errors, $payload, $party, true);
            }
        }
        foreach (['sender', 'subcontractor'] as $party) {
            if (isset($payload[$party]) && is_array($payload[$party])
                && ((string) ($payload[$party]['doc_type'] ?? '') !== '6'
                    || preg_match('/^[0-9]{11}$/', (string) ($payload[$party]['doc_number'] ?? '')) !== 1)) {
                $errors[] = ['code' => 'INVALID_PARTY', 'message' => 'La parte '.$party.' requiere RUC schemeID=6 de 11 dígitos.'];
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
            if (isset($shipment['weight_total']) && (float) $shipment['weight_total'] <= 0) {
                $errors[] = ['code' => 'INVALID_SHIPMENT', 'message' => 'El peso bruto debe ser positivo.'];
            }
            if (isset($shipment['weight_unit']) && !in_array((string) $shipment['weight_unit'], ['KGM', 'TNE'], true)) {
                $errors[] = ['code' => 'INVALID_SHIPMENT', 'message' => 'La unidad de peso debe ser KGM o TNE.'];
            }
            foreach (['departure', 'arrival'] as $direction) {
                if (!isset($shipment[$direction])) {
                    continue;
                }
                $value = $shipment[$direction];
                if (!is_array($value) || preg_match('/^[0-9]{6}$/', (string) ($value['ubigeo'] ?? '')) !== 1) {
                    $errors[] = ['code' => 'INVALID_SHIPMENT', 'message' => 'El ubigeo de '.$direction.' debe tener 6 dígitos.'];
                }
            }
            if (isset($shipment['transfer_date'])
                && preg_match('/^\d{4}-\d{2}-\d{2}/', (string) $shipment['transfer_date']) !== 1) {
                $errors[] = ['code' => 'INVALID_START_DATE', 'message' => 'La fecha de traslado no es válida.'];
            }
        }

        $this->validateIndicators($errors, $payload);

        if (!isset($payload['vehicle']) || !is_array($payload['vehicle'])
            || preg_match('/^[A-Z0-9]{6,8}$/', (string) ($payload['vehicle']['plate'] ?? '')) !== 1) {
            $errors[] = ['code' => 'INVALID_VEHICLE', 'message' => 'La guía 31 requiere la placa del vehículo principal.'];
        }
        $secondaryVehicles = $payload['secondary_vehicles'] ?? [];
        if (is_array($secondaryVehicles) && count($secondaryVehicles) > 2) {
            $errors[] = ['code' => 'INVALID_VEHICLE', 'message' => 'La guía 31 admite como máximo dos vehículos secundarios.'];
        }

        $driver = $payload['driver'] ?? null;
        if (!is_array($driver)) {
            $errors[] = ['code' => 'INVALID_DRIVER', 'message' => 'La guía 31 requiere un conductor principal.'];
        } else {
            foreach (['doc_type', 'doc_number', 'first_name', 'family_name', 'license'] as $field) {
                if (!isset($driver[$field]) || trim((string) $driver[$field]) === '') {
                    $errors[] = ['code' => 'INVALID_DRIVER', 'message' => 'El conductor requiere '.$field.'.'];
                }
            }
            if (isset($driver['doc_type']) && (string) $driver['doc_type'] === '1'
                && preg_match('/^\d{8}$/', (string) ($driver['doc_number'] ?? '')) !== 1) {
                $errors[] = ['code' => 'INVALID_DRIVER', 'message' => 'El conductor con DNI requiere 8 dígitos.'];
            }
        }
        $secondaryDrivers = $payload['secondary_drivers'] ?? [];
        if (is_array($secondaryDrivers) && count($secondaryDrivers) > 2) {
            $errors[] = ['code' => 'INVALID_DRIVER', 'message' => 'La guía 31 admite como máximo dos conductores secundarios.'];
        }

        $items = $payload['items'] ?? null;
        if (!is_array($items) || $items === []) {
            $errors[] = ['code' => 'INVALID_ITEMS', 'message' => 'La guía requiere al menos un bien trasladado.'];
        } else {
            foreach ($items as $item) {
                if (!is_array($item)) {
                    $errors[] = ['code' => 'INVALID_ITEMS', 'message' => 'Cada bien debe ser un objeto.'];
                    continue;
                }
                foreach (['code', 'description', 'quantity', 'unit'] as $field) {
                    if (!isset($item[$field]) || trim((string) $item[$field]) === '') {
                        $errors[] = ['code' => 'INVALID_ITEMS', 'message' => 'Cada bien requiere '.$field.'.'];
                    }
                }
                if (isset($item['quantity']) && (float) $item['quantity'] <= 0) {
                    $errors[] = ['code' => 'INVALID_ITEMS', 'message' => 'La cantidad del bien debe ser positiva.'];
                }
                if (($item['normalized_good'] ?? false) === true
                    && preg_match('/^\d{10}$/', (string) ($item['tariff_code'] ?? '')) !== 1) {
                    $errors[] = ['code' => 'INVALID_ITEM_TARIFF', 'message' => 'El bien normalizado exige partida arancelaria de 10 dígitos.'];
                }
            }
        }

        $carrier = $payload['carrier'] ?? null;
        if (is_array($carrier) && isset($carrier['authorization']) && trim((string) $carrier['authorization']) !== ''
            && (!isset($carrier['authorization_entity']) || trim((string) $carrier['authorization_entity']) === '')) {
            $errors[] = ['code' => 'INVALID_CARRIER', 'message' => 'La autorización del transportista requiere entidad emisora.'];
        }
        if (isset($payload['vehicle']) && is_array($payload['vehicle'])
            && isset($payload['vehicle']['authorization']) && trim((string) $payload['vehicle']['authorization']) !== ''
            && (!isset($payload['vehicle']['authorization_entity']) || trim((string) $payload['vehicle']['authorization_entity']) === '')) {
            $errors[] = ['code' => 'INVALID_VEHICLE', 'message' => 'La autorización del vehículo requiere entidad emisora.'];
        }
        foreach ((array) ($payload['secondary_vehicles'] ?? []) as $value) {
            if (is_array($value) && isset($value['authorization']) && trim((string) $value['authorization']) !== ''
                && (!isset($value['authorization_entity']) || trim((string) $value['authorization_entity']) === '')) {
                $errors[] = ['code' => 'INVALID_VEHICLE', 'message' => 'La autorización del vehículo secundario requiere entidad emisora.'];
            }
        }

        return $errors;
    }

    /**
     * @param array<string, mixed> $payload
     */
    public function map(array $payload): Gre31Despatch
    {
        $issuerName = (string) $payload['issuer_name'];
        $company = (new Company())
            ->setRuc((string) $payload['issuer_ruc'])
            ->setRazonSocial($issuerName);

        $shipmentData = $payload['shipment'];
        $envio = (new Shipment())
            ->setCodTraslado((string) $shipmentData['transfer_code'])
            ->setModTraslado((string) $shipmentData['transfer_mode'])
            ->setFecTraslado($this->date((string) $shipmentData['transfer_date']))
            ->setPesoTotal((float) $shipmentData['weight_total'])
            ->setUndPesoTotal((string) $shipmentData['weight_unit'])
            ->setPartida($this->direction($shipmentData['departure']))
            ->setLlegada($this->direction($shipmentData['arrival']));

        if (isset($shipmentData['description']) && trim((string) $shipmentData['description']) !== '') {
            $envio->setDesTraslado((string) $shipmentData['description']);
        }
        if (isset($shipmentData['weight_support']) && trim((string) $shipmentData['weight_support']) !== '') {
            $envio->setSustentoPeso((string) $shipmentData['weight_support']);
        }
        if (isset($shipmentData['packages'])) {
            $envio->setNumBultos((int) $shipmentData['packages']);
        }
        $indicators = array_values(array_unique(array_map('strval', (array) ($shipmentData['indicators'] ?? []))));
        if ($indicators !== []) {
            $envio->setIndicadores($indicators);
        }
        if (isset($shipmentData['delivery_date']) && (string) $shipmentData['delivery_date'] !== '') {
            $envio->setFecEntregaBienes($this->date((string) $shipmentData['delivery_date']));
        }

        $carrier = is_array($payload['carrier'] ?? null) ? $payload['carrier'] : [];
        $transportista = (new Transportist())
            ->setTipoDoc('6')
            ->setNumDoc((string) $payload['issuer_ruc'])
            ->setRznSocial($issuerName);
        if (isset($carrier['mtc']) && trim((string) $carrier['mtc']) !== '') {
            $transportista->setNroMtc((string) $carrier['mtc']);
        }
        if (isset($carrier['authorization']) && trim((string) $carrier['authorization']) !== '') {
            $transportista->setAutorizacion(
                (new Autorizacion())
                    ->setNumero((string) $carrier['authorization'])
                    ->setCodEmisor((string) $carrier['authorization_entity'])
            );
        }
        $envio->setTransportista($transportista);

        $vehicle = $this->vehicle($payload['vehicle']);
        if (isset($payload['secondary_vehicles']) && is_array($payload['secondary_vehicles'])) {
            $secondary = [];
            foreach ($payload['secondary_vehicles'] as $value) {
                if (is_array($value)) {
                    $secondary[] = $this->vehicle($value);
                }
            }
            $vehicle->setSecundarios($secondary);
        }
        $envio->setVehiculo($vehicle);

        $drivers = [$this->driver($payload['driver'], 'Principal')];
        foreach ((array) ($payload['secondary_drivers'] ?? []) as $value) {
            if (is_array($value)) {
                $drivers[] = $this->driver($value, 'Secundario');
            }
        }
        $envio->setChoferes($drivers);

        $details = [];
        foreach ($payload['items'] as $item) {
            $detail = (new DespatchDetail())
                ->setCodigo((string) $item['code'])
                ->setDescripcion((string) $item['description'])
                ->setCantidad((float) $item['quantity'])
                ->setUnidad((string) $item['unit']);
            if (isset($item['gtin']) && trim((string) $item['gtin']) !== '') {
                $detail->setCodProdGS1((string) $item['gtin']);
            }
            if (isset($item['sunat_code']) && trim((string) $item['sunat_code']) !== '') {
                $detail->setCodProdSunat((string) $item['sunat_code']);
            }
            $attributes = [];
            if (isset($item['tariff_code']) && trim((string) $item['tariff_code']) !== '') {
                $attributes[] = (new DetailAttribute())
                    ->setCode('7020')
                    ->setName('Partida arancelaria')
                    ->setValue((string) $item['tariff_code']);
            }
            if (($item['normalized_good'] ?? false) === true) {
                $attributes[] = (new DetailAttribute())
                    ->setCode('7022')
                    ->setName('Indicador de bien normalizado')
                    ->setValue('1');
            }
            if ($attributes !== []) {
                $detail->setAtributos($attributes);
            }
            $details[] = $detail;
        }

        $document = (new Gre31Despatch())
            ->setVersion('2022')
            ->setTipoDoc('31')
            ->setSerie((string) $payload['series'])
            ->setCorrelativo((string) $payload['number'])
            ->setFechaEmision($this->date((string) $payload['issue_date']))
            ->setCompany($company)
            ->setDestinatario($this->client($payload['recipient']))
            ->setRemitente($this->client($payload['sender']))
            ->setEnvio($envio)
            ->setDetails($details);

        if (isset($payload['note']) && trim((string) $payload['note']) !== '') {
            $document->setObservacion((string) $payload['note']);
        }
        if (isset($payload['annotation']) && trim((string) $payload['annotation']) !== '') {
            $document->setAnotacion((string) $payload['annotation']);
        }
        if (isset($payload['subcontractor']) && is_array($payload['subcontractor'])) {
            $document->setSubcontratador($this->client($payload['subcontractor']));
        }
        if (isset($payload['payer']) && is_array($payload['payer'])) {
            $document->setPagador($this->client($payload['payer']));
        }
        $related = [];
        foreach ((array) ($payload['related_documents'] ?? []) as $value) {
            if (!is_array($value)) {
                continue;
            }
            $related[] = (new AdditionalDoc())
                ->setNro((string) ($value['number'] ?? ''))
                ->setTipo((string) ($value['type'] ?? ''))
                ->setTipoDesc((string) ($value['type_description'] ?? ''))
                ->setEmisor(isset($value['issuer_ruc']) ? (string) $value['issuer_ruc'] : null);
        }
        if ($related !== []) {
            $document->setAddDocs($related);
        }

        return $document;
    }

    /**
     * @param array<int, array{code:string,message:string}> $errors
     * @param array<string, mixed> $payload
     */
    private function validateParty(array &$errors, array $payload, string $key, bool $documentRequired): void
    {
        $party = $payload[$key] ?? null;
        if (!is_array($party)) {
            $errors[] = ['code' => 'INVALID_PARTY', 'message' => 'Falta la parte '.$key.'.'];
            return;
        }
        foreach (['doc_type', 'doc_number', 'name'] as $field) {
            if (!isset($party[$field]) || trim((string) $party[$field]) === '') {
                $errors[] = ['code' => 'INVALID_PARTY', 'message' => 'La parte '.$key.' requiere '.$field.'.'];
            }
        }
        if ($documentRequired && preg_match('/^[0-9A-Za-z]{8,15}$/', (string) ($party['doc_number'] ?? '')) !== 1) {
            $errors[] = ['code' => 'INVALID_PARTY', 'message' => 'El documento de '.$key.' no es válido.'];
        }
    }

    /**
     * @param array<int, array{code:string,message:string}> $errors
     * @param array<string, mixed> $payload
     */
    private function validateIndicators(array &$errors, array $payload): void
    {
        $raw = $payload['shipment']['indicators'] ?? [];
        if (!is_array($raw)) {
            $errors[] = ['code' => 'INVALID_INDICATOR', 'message' => 'Los indicadores deben ser una lista.'];
            return;
        }
        $indicators = array_map('strval', $raw);
        if (count($indicators) !== count(array_unique($indicators))) {
            $errors[] = ['code' => 'INVALID_INDICATOR', 'message' => 'No se permite repetir indicadores.'];
        }
        $payers = 0;
        foreach ($indicators as $indicator) {
            if (!in_array($indicator, self::INDICATORS, true)) {
                $errors[] = ['code' => 'INVALID_INDICATOR', 'message' => 'Indicador no permitido: '.$indicator];
            }
            if (strpos($indicator, self::PAYER_PREFIX) === 0) {
                $payers++;
            }
        }
        if ($payers > 1) {
            $errors[] = ['code' => 'INVALID_INDICATOR', 'message' => 'Solo se permite un indicador de pagador de flete.'];
        }
        if (in_array(self::SUBCONTRACT, $indicators, true) && !isset($payload['subcontractor'])) {
            $errors[] = ['code' => 'MISSING_SUBCONTRACTOR', 'message' => 'El indicador de subcontratación exige subcontratador.'];
        }
        if (in_array(self::PAYER_THIRD, $indicators, true) && !isset($payload['payer'])) {
            $errors[] = ['code' => 'MISSING_PAYER', 'message' => 'El pagador del flete por tercero exige sus datos.'];
        }
    }

    /**
     * @param array<string, mixed> $value
     */
    private function client(array $value): Client
    {
        return (new Client())
            ->setTipoDoc((string) $value['doc_type'])
            ->setNumDoc((string) $value['doc_number'])
            ->setRznSocial((string) $value['name']);
    }

    /**
     * @param array<string, mixed> $value
     */
    private function direction(array $value): Direction
    {
        $direction = new Direction((string) $value['ubigeo'], (string) ($value['address'] ?? ''));
        if (isset($value['cod_local']) && trim((string) $value['cod_local']) !== '') {
            $direction->setCodLocal((string) $value['cod_local']);
        }
        if (isset($value['issuer_ruc']) && trim((string) $value['issuer_ruc']) !== '') {
            $direction->setRuc((string) $value['issuer_ruc']);
        }
        if (isset($value['latitude']) && $value['latitude'] !== '') {
            $direction->setLatitud((float) $value['latitude']);
        }
        if (isset($value['longitude']) && $value['longitude'] !== '') {
            $direction->setLongitud((float) $value['longitude']);
        }

        return $direction;
    }

    /**
     * @param array<string, mixed> $value
     */
    private function vehicle(array $value): Vehicle
    {
        $vehicle = (new Vehicle())->setPlaca((string) $value['plate']);
        if (isset($value['circulation']) && trim((string) $value['circulation']) !== '') {
            $vehicle->setNroCirculacion((string) $value['circulation']);
        }
        if (isset($value['authorization']) && trim((string) $value['authorization']) !== '') {
            $vehicle->setNroAutorizacion((string) $value['authorization']);
            $vehicle->setCodEmisor((string) $value['authorization_entity']);
        }

        return $vehicle;
    }

    /**
     * @param array<string, mixed> $value
     */
    private function driver(array $value, string $type): Driver
    {
        return (new Driver())
            ->setTipo($type)
            ->setTipoDoc((string) $value['doc_type'])
            ->setNroDoc((string) $value['doc_number'])
            ->setNombres((string) $value['first_name'])
            ->setApellidos((string) $value['family_name'])
            ->setLicencia((string) $value['license']);
    }

    /**
     * Normalizes a date to the Peru transfer date without timezone shifting.
     */
    private function date(string $value): DateTime
    {
        $day = substr(trim($value), 0, 10);

        return new DateTime($day.' 00:00:00', new DateTimeZone(TimeZonePe::DEFAULT));
    }
}

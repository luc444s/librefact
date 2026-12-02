<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Builder\BuilderInterface;
use Greenter\Model\DocumentInterface;
use Greenter\Model\TimeZonePe;
use Greenter\Xml\Builder\TwigBuilder;
use Greenter\Xml\Filter\FormatFilter;
use Twig\Environment;
use Twig\Extension\CoreExtension;
use Twig\Loader\FilesystemLoader;
use Twig\TwigFilter;

/**
 * Specialized UBL 2.1 builder for GRE Transportista 31.
 *
 * It extends the Greenter Twig builder only to register a repo-local template
 * loader. The template reuses the Greenter models, filters and partials while
 * adding the nodes Greenter 5.5 does not emit.
 */
final class Gre31DespatchBuilder extends TwigBuilder implements BuilderInterface
{
    public function __construct(array $options = [])
    {
        parent::__construct($options);

        $loader = new FilesystemLoader([
            dirname(__DIR__, 2).'/templates',
            dirname(__DIR__, 2).'/vendor/greenter/greenter/packages/xml/src/Xml/Templates',
        ]);
        $twig = new Environment($loader, $options);
        $format = new FormatFilter();
        $twig->addFilter(new TwigFilter('n_format', [$format, 'number']));
        $twig->addFilter(new TwigFilter('n_format_limit', [$format, 'numberLimit']));
        $extension = $twig->getExtension(CoreExtension::class);
        if ($extension instanceof CoreExtension) {
            $extension->setTimezone(TimeZonePe::DEFAULT);
        }
        $this->twig = $twig;
    }

    public function build(DocumentInterface $document): ?string
    {
        if (!$document instanceof Gre31Despatch) {
            throw new \InvalidArgumentException('Gre31DespatchBuilder requiere un Gre31Despatch.');
        }

        return $this->render('gre31/despatch31.xml.twig', $document);
    }
}
